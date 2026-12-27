# Roadmap

In order of value.

1. **Deploy to a real Azure subscription**, work through the
   [checklist](docs/deployment.md#5-check-what-unity-catalog-really-does) and record the evidence.
2. **Measure the Genie Agent** on the benchmark questions, with and without the metric views.
3. **Report orphans:** orders for unknown buildings, readings for unknown zones, notes for unknown
   orders.
4. **Deployment workflow** with workload identity federation and an approval step for production.
5. **Measure cost and run time** at 100 times the demo volume, from the billing system table.
6. **Custom agent** that combines the metric views with a client's notes, evaluated with MLflow.
7. **Dashboard** on the metric views.
8. **Near real-time alerts** for orders about to miss their target.
