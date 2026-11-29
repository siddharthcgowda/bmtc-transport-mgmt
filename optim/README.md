# optim/

Bus-to-route allocation optimizer — **Milestone 4**.

Two-stage integer linear program (PuLP + CBC) minimising expected standee-trips subject to
availability, compatibility, minimum-service and reserve constraints. Formulation:
[`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) §6.
