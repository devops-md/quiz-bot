"""Validation and sanitization of LLM output for Telegram Quiz poll requirements."""

import logging
import random
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src.models import GeneratedQuestion, QuizPollPayload, QuizRecord

logger = logging.getLogger(__name__)

# Telegram Bot API hard limits
MAX_QUESTION_LEN = 300
MAX_OPTION_LEN = 100
MAX_EXPLANATION_LEN = 200


class ValidationError(Exception):
    """Raised when generated question violates Telegram limits or semantic constraints."""
    pass


def resolve_correct_option(
    options: List[str],
    correct_answer: Optional[str],
    correct_option_id: Optional[int],
    explanation: str,
) -> str:
    """
    Deterministically resolves the true correct option string, protecting against
    LLM off-by-one errors (1-based vs 0-based), index hallucinations, and token misalignment.
    """
    clean_options = [opt.strip() for opt in options]

    # Strategy 1: Match by correct_answer text if provided
    if correct_answer and correct_answer.strip():
        ans_target = correct_answer.strip().lower()
        # 1a. Exact match
        for opt in clean_options:
            if opt.lower() == ans_target:
                return opt
        # 1b. Substring containment
        matches = [opt for opt in clean_options if ans_target in opt.lower() or opt.lower() in ans_target]
        if len(matches) == 1:
            return matches[0]

    # Strategy 2: Cross-check explanation against options
    # LLMs frequently quote or directly state the correct answer in the explanation
    exp_lower = explanation.strip().lower()
    explanation_matches = []
    for opt in clean_options:
        opt_lower = opt.lower()
        if opt_lower in exp_lower or exp_lower in opt_lower:
            explanation_matches.append(opt)
        else:
            opt_words = set(re.findall(r"\w+", opt_lower))
            exp_words = set(re.findall(r"\w+", exp_lower))
            sig_overlap = [w for w in opt_words.intersection(exp_words) if len(w) > 3]
            if len(sig_overlap) >= 3 and (len(sig_overlap) / max(len(opt_words), 1)) >= 0.5:
                explanation_matches.append(opt)

    # Strategy 3: Evaluate provided correct_option_id
    if correct_option_id is not None:
        candidate_idx = None
        if correct_option_id == 4:
            # 1-based indexing detected (choices 1, 2, 3, 4)
            candidate_idx = 3
        elif 0 <= correct_option_id <= 3:
            candidate_idx = correct_option_id

        if candidate_idx is not None:
            candidate_opt = clean_options[candidate_idx]

            # If explanation strongly pointed to a SINGLE, DIFFERENT option,
            # detect the contradiction and prefer the explanation match
            if len(explanation_matches) == 1 and explanation_matches[0] != candidate_opt:
                logger.warning(
                    f"Conflict detected: correct_option_id={correct_option_id} ('{candidate_opt}') "
                    f"contradicts explanation match ('{explanation_matches[0]}'). "
                    f"Auto-correcting to explanation match."
                )
                return explanation_matches[0]

            return candidate_opt

    # If only explanation matched a single option
    if len(explanation_matches) == 1:
        return explanation_matches[0]

    raise ValidationError(
        f"Unable to reliably resolve correct option. Options={clean_options}, "
        f"correct_answer='{correct_answer}', correct_option_id={correct_option_id}"
    )


def validate_and_format_quiz(
    raw_data: Dict[str, Any],
    domain: str,
    subdomain: str,
    difficulty: str = "intermediate",
    source: str = "ollama",
) -> Tuple[QuizPollPayload, QuizRecord]:
    """
    Validates LLM raw response against Pydantic model and Telegram limits,
    randomizes option placement, and prepares Telegram payload + history record.
    """
    try:
        model = GeneratedQuestion(**raw_data)
    except Exception as exc:
        logger.error(f"Failed to parse LLM response into GeneratedQuestion model: {exc}")
        raise ValidationError(f"Model validation error: {exc}") from exc

    # Sanity checks on length
    if len(model.question) > MAX_QUESTION_LEN:
        raise ValidationError(
            f"Question length ({len(model.question)}) exceeds Telegram limit ({MAX_QUESTION_LEN})"
        )

    for i, opt in enumerate(model.options):
        if len(opt) > MAX_OPTION_LEN:
            raise ValidationError(
                f"Option {i} length ({len(opt)}) exceeds Telegram limit ({MAX_OPTION_LEN})"
            )

    # Ensure options are unique
    if len(set(opt.strip().lower() for opt in model.options)) != 4:
        raise ValidationError("Quiz options must contain 4 unique choices")

    # Telegram explanation limit
    explanation = model.explanation.strip()
    if len(explanation) > MAX_EXPLANATION_LEN:
        explanation = explanation[: MAX_EXPLANATION_LEN - 3] + "..."

    # Deterministically resolve the true correct answer string
    correct_answer = resolve_correct_option(
        options=model.options,
        correct_answer=model.correct_answer,
        correct_option_id=model.correct_option_id,
        explanation=explanation,
    )

    # Shuffle options to avoid LLM position bias
    options = list(model.options)
    random.shuffle(options)
    shuffled_correct_id = options.index(correct_answer)

    poll_payload = QuizPollPayload(
        question=model.question,
        options=options,
        correct_option_id=shuffled_correct_id,
        explanation=explanation,
    )

    record_id = f"{domain[:4]}-{uuid.uuid4().hex[:8]}"
    history_record = QuizRecord(
        id=record_id,
        domain=domain,
        subdomain=subdomain,
        difficulty=difficulty,
        question=model.question,
        options=options,
        correct_option_id=shuffled_correct_id,
        explanation=explanation,
        source=source,  # type: ignore
    )

    return poll_payload, history_record

