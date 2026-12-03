# NovaMart – Amazon Bedrock Knowledge Bases

## 1. Overview

NovaMart uses three Amazon Bedrock Knowledge Bases to implement multi-agent Retrieval-Augmented Generation (RAG).

Each Knowledge Base contains a separate category of customer support policies:

1. Returns Policy
2. Shipping Policy
3. Warranty Policy

The Policy Agent coordinates three specialized retriever agents. Each retriever queries its corresponding Knowledge Base. The three retrieval operations execute concurrently using Python's `ThreadPoolExecutor`.

## 2. AWS Configuration

| Configuration | Value |
|---|---|
| AWS Service | Amazon Bedrock Knowledge Bases |
| AWS Region | `us-east-1` |
| Embedding Model | Amazon Titan Text Embeddings V2 |
| Embedding Model ID | `amazon.titan-embed-text-v2:0` |
| Vector Storage | Amazon S3 Vectors |
| Vector Bucket | `udacity-agentcore-vectors-057941663411-9afb8d90` |
| AWS Account ID | `057941663411` |

All three Knowledge Bases use the S3 Vectors infrastructure provisioned by the NovaMart CloudFormation stack.

## 3. Knowledge Base Inventory

| Knowledge Base | Knowledge Base ID | Source Directory | Vector Index |
|---|---|---|---|
| Returns Policy | `BZ9HZZ45TH` | `policies/returns/` | `returns-policy-index` |
| Shipping Policy | `LXAD27HMJ5` | `policies/shipping/` | `shipping-policy-index` |
| Warranty Policy | `D05E4OVFUR` | `policies/warranty/` | `warranty-policy-index` |

### 3.1 Returns Policy Knowledge Base

**Knowledge Base ID:** `BZ9HZZ45TH`

**Source directory:** `policies/returns/`

**Vector index:** `returns-policy-index`

Purpose:

Provides policy information concerning product returns, refund eligibility, return windows, and customer-tier-specific return conditions.

### 3.2 Shipping Policy Knowledge Base

**Knowledge Base ID:** `LXAD27HMJ5`

**Source directory:** `policies/shipping/`

**Vector index:** `shipping-policy-index`

Purpose:

Provides information about shipping conditions, delivery policies, shipping timeframes, and related customer support requirements.

### 3.3 Warranty Policy Knowledge Base

**Knowledge Base ID:** `D05E4OVFUR`

**Source directory:** `policies/warranty/`

**Vector index:** `warranty-policy-index`

Purpose:

Provides warranty information, product coverage conditions, and warranty durations based on product categories and customer tiers.

The configured warranty terms distinguish between general coverage, electronics coverage, and Premium customer benefits.

## 4. Embedding and Vector Storage Architecture

All three Knowledge Bases use Amazon Titan Text Embeddings V2:

`amazon.titan-embed-text-v2:0`

The embedding model converts policy document content into numerical vector representations. These vectors are stored in the corresponding S3 Vectors indexes.

| Knowledge Base | Embedding Model | Vector Storage |
|---|---|---|
| Returns | Titan Text Embeddings V2 | `returns-policy-index` |
| Shipping | Titan Text Embeddings V2 | `shipping-policy-index` |
| Warranty | Titan Text Embeddings V2 | `warranty-policy-index` |

## 5. Data Source Synchronization

The policy documents were uploaded to the NovaMart policy documents S3 bucket and ingested into their corresponding Knowledge Bases.

| Knowledge Base | Policy Documents | Ingestion Status |
|---|---|---|
| Returns | `policies/returns/` | Completed |
| Shipping | `policies/shipping/` | Completed |
| Warranty | `policies/warranty/` | Completed |

The initial ingestion process completed successfully for all three Knowledge Bases.

## 6. Multi-Agent RAG Integration

The Policy Agent uses three specialized retriever agents:

| Retriever Agent | Knowledge Base |
|---|---|
| `ReturnsPolicyRetrieverAgent` | Returns Policy |
| `ShippingPolicyRetrieverAgent` | Shipping Policy |
| `WarrantyPolicyRetrieverAgent` | Warranty Policy |

Each retriever invokes `retrieve_from_knowledge_base()` with its corresponding Knowledge Base ID.

The coordinating Policy Agent exposes the `search_all_policies` tool.

### Parallel Retrieval

The implementation uses:

- `ThreadPoolExecutor(max_workers=3)`
- `as_completed()` to collect completed retrieval operations
- Three independent Knowledge Base retrieval calls
- Aggregation of the results from all three retrievers

This allows the Policy Agent to retrieve relevant information from Returns, Shipping, and Warranty policies concurrently.

### Retrieval Workflow

```text
                 OrchestratorAgent
                         |
                         v
                     PolicyAgent
                         |
                  search_all_policies
                         |
              ThreadPoolExecutor(3)
                         |
          +--------------+--------------+
          |              |              |
          v              v              v
       Returns        Shipping       Warranty
       Retriever      Retriever      Retriever
          |              |              |
          v              v              v
       Returns         Shipping       Warranty
          KB              KB             KB
          |              |              |
          +--------------+--------------+
                         |
                         v
                  Aggregate Results
                         |
                         v
                 CommunicationAgent
                         |
                         v
                  Customer Response
```

## 7. Verification

The Knowledge Base implementation was tested using:

```bash
python tests/test_agent.py task5
```

The Task 5 evaluation passed as part of the complete project evaluation:

```text
python tests/test_agent.py all

Score: 120/120 pts (100%)
Perfect score! All tasks complete.
```

The Task 5 evaluation verifies Knowledge Base configuration and parallel retrieval functionality.

## 8. Environment Configuration

The following environment variables identify the three Knowledge Bases:

```dotenv
RETURNS_KB_ID=BZ9HZZ45TH
SHIPPING_KB_ID=LXAD27HMJ5
WARRANTY_KB_ID=D05E4OVFUR
```

These identifiers are configured in the project's `.env` file and loaded through `config.py`.

## 9. Conclusion

NovaMart implements a three-Knowledge-Base RAG architecture using Amazon Bedrock Knowledge Bases, Titan Text Embeddings V2, and Amazon S3 Vectors.

The architecture separates Returns, Shipping, and Warranty policy retrieval into specialized agents. Parallel execution reduces sequential retrieval overhead and allows the coordinating Policy Agent to aggregate information across all three policy domains before the Communication Agent prepares the customer-facing response.