import pytest
from src.generator.validator import validate_and_format_quiz, ValidationError


def test_validator_shuffling_and_correctness():
    raw_data = {
        "question": "Which component manages node lifecycle in K8s?",
        "options": [
            "Node Lifecycle Controller",
            "CoreDNS",
            "Ingress Nginx",
            "Kubelet Daemon",
        ],
        "correct_option_id": 0,
        "explanation": "Node lifecycle controller monitors heartbeats.",
    }

    payload, record = validate_and_format_quiz(
        raw_data=raw_data,
        domain="containers_and_orchestration",
        subdomain="Kubernetes Control Plane",
    )

    # Verify that the correct option ID points to the expected correct string even after shuffling
    correct_str = payload.options[payload.correct_option_id]
    assert correct_str == "Node Lifecycle Controller"
    assert len(payload.options) == 4
    assert record.domain == "containers_and_orchestration"
    assert record.subdomain == "Kubernetes Control Plane"
    assert record.question == raw_data["question"]


def test_validator_rejects_malformed_json():
    with pytest.raises(ValidationError):
        validate_and_format_quiz(
            raw_data={"invalid": "payload"},
            domain="test",
            subdomain="test",
        )


def test_validator_resolves_with_correct_answer_string():
    raw_data = {
        "question": "What is the primary purpose of Sigstore?",
        "options": [
            "SBOM generation",
            "Vulnerability scanning",
            "Dependency auditing",
            "Artifact signing and verification",
        ],
        "correct_answer": "Artifact signing and verification",
        "correct_option_id": 0,  # Intentionally wrong ID to test priority of correct_answer text
        "explanation": "Sigstore automates signing and verification.",
    }

    payload, _ = validate_and_format_quiz(
        raw_data=raw_data,
        domain="devsecops",
        subdomain="Supply Chain",
    )

    correct_str = payload.options[payload.correct_option_id]
    assert correct_str == "Artifact signing and verification"


def test_validator_auto_corrects_sigstore_real_world_case():
    """Reproduces the exact Qwen failure case reported in production."""
    raw_data = {
        "question": "What is the primary function of Sigstore in a software supply chain?",
        "options": [
            "To create and manage software bills of materials (SBOMs)",
            "To scan for common vulnerabilities and security issues",
            "To manage software dependencies and vulnerabilities",
            "To automate the signing and verification of software artifacts",
        ],
        "correct_option_id": 1,  # LLM hallucinates index 1 (scanning)
        "explanation": "Automate the signing and verification of software artifacts",  # Explanation quotes option 3
    }

    payload, _ = validate_and_format_quiz(
        raw_data=raw_data,
        domain="devsecops",
        subdomain="Software Supply Chain Security (SBOM, Sigstore/Cosign, SLSA)",
    )

    correct_str = payload.options[payload.correct_option_id]
    assert correct_str == "To automate the signing and verification of software artifacts"


def test_validator_handles_1_based_indexing():
    raw_data = {
        "question": "Which tool provides eBPF networking in K8s?",
        "options": ["Flannel", "Calico IPAM", "Weave Net", "Cilium"],
        "correct_option_id": 4,  # 1-based indexing for option 4
        "explanation": "Cilium provides eBPF networking and security.",
    }

    payload, _ = validate_and_format_quiz(
        raw_data=raw_data,
        domain="containers_and_orchestration",
        subdomain="Networking",
    )

    correct_str = payload.options[payload.correct_option_id]
    assert correct_str == "Cilium"


def test_validator_rejects_duplicate_options():
    raw_data = {
        "question": "Which tool is for IaC?",
        "options": ["Terraform", "terraform", "Ansible", "Pulumi"],
        "correct_option_id": 0,
        "explanation": "Terraform is declarative IaC.",
    }

    with pytest.raises(ValidationError, match="unique choices"):
        validate_and_format_quiz(
            raw_data=raw_data,
            domain="infrastructure_as_code",
            subdomain="Terraform",
        )


