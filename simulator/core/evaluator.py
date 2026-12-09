# Resultados de controle reservados ao motor, não às respostas do participante.
RESERVED_RESULTS = {"incorrect", "manual", "timeout", "complete"}


def validate_answer_routes(evaluation, transitions):
    """Valida o mapa opcional de ações para resultados de transição."""
    if "answers" not in evaluation:
        return
    if evaluation.get("type") != "automatic" or "expected" in evaluation:
        raise ValueError("Use answers apenas em avaliação automática, sem expected.")
    answers = evaluation["answers"]
    if not isinstance(answers, dict) or not answers:
        raise ValueError("answers precisa ser um dicionário não vazio.")
    for answer, result in answers.items():
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Cada resposta em answers deve ser um texto não vazio.")
        if (not isinstance(result, str) or not result.strip()
                or result in RESERVED_RESULTS or result not in transitions):
            raise ValueError("Cada resposta deve apontar para uma transição válida e não reservada.")


class Evaluator:
    """Avalia as respostas enviadas pelo participante."""

    def evaluate(self, flow, answer):
        """Compara a resposta do participante com os critérios do fluxo."""

        evaluation = flow.evaluation

        if evaluation.get("type") == "manual":
            return "manual"

        if "answers" in evaluation:
            validate_answer_routes(evaluation, flow.transitions)
            # O modo novo usa textos exatos; JSON de outros tipos é uma resposta incorreta.
            return evaluation["answers"].get(answer, "incorrect") if isinstance(answer, str) else "incorrect"

        expected = evaluation.get("expected")

        if expected is None:
            raise ValueError(
                f"Critérios de avaliação não definidos no fluxo: {flow.id}"
            )

        if answer == expected:
            return "correct"

        return "incorrect"
