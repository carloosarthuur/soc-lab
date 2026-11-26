from simulator.core.scenario import SimulationScenario
from simulator.core.flow import SimulationFlow


brute_force_flow = SimulationFlow(
    id="ssh_brute_force_attempts",
    events=[
        {
            "delay": 0,
            "user": "alice",
            "source_ip": "192.168.1.20",
            "outcome": "success"
        },
        {
            "delay": 15,
            "user": "bob",
            "source_ip": "192.168.1.25",
            "outcome": "success"
        },
        {
            "delay": 30,
            "user": "admin",
            "source_ip": "203.0.113.50",
            "outcome": "failure"
        },
        {
            "delay": 5,
            "user": "admin",
            "source_ip": "203.0.113.50",
            "outcome": "failure"
        },
        {
            "delay": 5,
            "user": "admin",
            "source_ip": "203.0.113.50",
            "outcome": "failure"
        },
        {
            "delay": 5,
            "user": "admin",
            "source_ip": "203.0.113.50",
            "outcome": "failure"
        },
        {
            "delay": 15,
            "user": "carlos",
            "source_ip": "192.168.1.30",
            "outcome": "success"
        }
    ],
    evaluation={"type": "manual"},
    transitions={"correct": None}
)


SCENARIO = SimulationScenario(
    id="ssh_brute_force",
    name="Simulação de força bruta SSH",
    flows=[brute_force_flow],
    initial_flow_id=brute_force_flow.id
)