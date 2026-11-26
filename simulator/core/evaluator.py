class Evaluator:
    """Avalia as respostas enviadas pelo participante."""

    def evaluate(self, flow, answer):
        """Compara a resposta do participante com os critérios do fluxo."""

        evaluation = flow.evaluation

        if evaluation.get("type") == "manual":
            return "manual"

        expected = evaluation.get("expected")

        if expected is None:
            raise ValueError(
                f"Critérios de avaliação não definidos no fluxo: {flow.id}"
            )

        if answer == expected:
            return "correct"

        return "incorrect"
