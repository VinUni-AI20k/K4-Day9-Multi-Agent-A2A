# Multi-Agent Architecture

## Flow Diagram

```mermaid
graph TD
    Input[Input JSON] --> Coordinator
    Coordinator --> CustomerAgent
    CustomerAgent --> OrderProductAgent
    OrderProductAgent --> PaymentAgent
    PaymentAgent --> DeliveryAgent
    DeliveryAgent --> PolicyAgent
    PolicyAgent --> VerifierAgent
    VerifierAgent --> Output[Final JSON]
```

## Agent Roles
- **Coordinator Agent**: Receives the case, initializes the state schema, and starts the workflow.
- **Customer Agent**: Queries the customer dataset to find the unique customer ID and related orders to detect repeat customers.
- **Order & Product Agent**: Extracts items, products, and categories related to the order. Determines multi-item, multi-seller, and multiple-category issues.
- **Payment Agent**: Sums up the payments, compares against expected total (item + freight), and checks for splits or mismatches.
- **Delivery Agent**: Calculates delivery variance (actual vs estimated delivery) and seller handoff variance (actual vs shipping limit). Identifies late handoffs.
- **Policy Agent**: Applies the `EC_POLICY_V2` rules based on the collected context. Determines primary and secondary issues, responsible parties, refund amounts, actions, and evidence IDs. Uses a rule-based engine coupled with a <=10B model.
- **Verifier Agent**: Final step that constructs the exact JSON schema and validates constraints (e.g. array limits, null handling).
