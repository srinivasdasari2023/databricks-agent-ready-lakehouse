# Roadmap

In order of value.

1. **Correct the Genie Agent's wrong answer** (it ranked rooms by month) and measure it again on new
   questions, with and without the metric views.
2. **Apply the Azure Terraform** to a real subscription and record the evidence.
3. **Report orphans:** orders for unknown buildings, readings for unknown zones, notes for unknown
   orders.
4. **Deployment workflow** with workload identity federation and an approval step for production.
5. **Measure cost and run time** at 100 times the demo volume, from the billing system table.
6. **Custom agent** that combines the metric views with a client's notes, evaluated with MLflow.
7. **Dashboard** on the metric views.
8. **Near real-time alerts** for orders about to miss their target.
