"""Cenário de diagnóstico local; não faz parte da competição."""
from simulator.core.flow import SimulationFlow
from simulator.core.scenario import SimulationScenario


def event(delay, action, outcome, message):
    return dict(delay=delay, user="demo-admin", source_ip="203.0.113.50",
                outcome=outcome, action=action, dataset="soc.interaction_demo",
                message=message)


first = SimulationFlow(
    id="demo_auth", events=[
        event(0, "ssh_login", "failure", "Diagnóstico: falha de autenticação SSH"),
        event(10, "ssh_login", "failure", "Diagnóstico: nova falha SSH"),
        event(120, "ssh_login", "failure", "Diagnóstico: tentativa final SSH"),
    ], evaluation={"type": "automatic", "expected": "block_ip:203.0.113.50"},
    transitions={"correct": "demo_containment"},
)
second = SimulationFlow(
    id="demo_containment", events=[
        event(0, "ip_blocked", "success", "Diagnóstico: IP bloqueado"),
        event(120, "containment_check", "success", "Diagnóstico: fim da janela de confirmação"),
    ], evaluation={"type": "automatic", "expected": "confirm_containment"},
    transitions={"correct": None},
)
SCENARIO = SimulationScenario(id="interaction_demo", name="Diagnóstico de interação",
                              flows=[first, second], initial_flow_id=first.id)
