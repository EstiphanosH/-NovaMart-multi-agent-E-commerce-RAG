
"""Create or reuse the three NovaMart Bedrock Knowledge Bases.

Uses existing S3 Vectors indexes and existing policy documents.
Safe to rerun without creating duplicate Knowledge Bases or data sources.
"""

import sys
import time

sys.path.insert(0, "src")

import boto3
import config


agent = boto3.client("bedrock-agent", region_name=config.AWS_REGION)

EMBED_MODEL_ARN = (
    f"arn:aws:bedrock:{config.AWS_REGION}::foundation-model/"
    "amazon.titan-embed-text-v2:0"
)

POLL_INTERVAL = 10
MAX_WAIT_SECONDS = 900

KBS = [
    (
        "RETURNS_KB_ID",
        "novamart-returns-kb",
        "policies/returns/",
        config.RETURNS_VECTOR_INDEX,
    ),
    (
        "SHIPPING_KB_ID",
        "novamart-shipping-kb",
        "policies/shipping/",
        config.SHIPPING_VECTOR_INDEX,
    ),
    (
        "WARRANTY_KB_ID",
        "novamart-warranty-kb",
        "policies/warranty/",
        config.WARRANTY_VECTOR_INDEX,
    ),
]


def wait_for_status(get_status, accepted, label):
    """Poll until a resource reaches an accepted status or fails."""
    deadline = time.monotonic() + MAX_WAIT_SECONDS

    while time.monotonic() < deadline:
        status = get_status()

        if status in accepted:
            print(f"  {label}: {status}")
            return status

        if status in {
            "FAILED",
            "CREATE_FAILED",
            "DELETE_FAILED",
            "DELETING",
            "STOPPED",
        }:
            raise RuntimeError(f"{label} entered unexpected status: {status}")

        print(f"  Waiting for {label}: {status}")
        time.sleep(POLL_INTERVAL)

    raise TimeoutError(f"Timed out waiting for {label}")


def find_by_name(operation, result_key, name, **kwargs):
    """Find an exact resource name, handling API pagination."""
    paginator = agent.get_paginator(operation)

    for page in paginator.paginate(**kwargs):
        for item in page[result_key]:
            if item.get("name") == name:
                return item

    return None


def get_or_create_knowledge_base(name, index):
    """Reuse an existing Knowledge Base or create it."""
    expected_index_arn = (
        f"{config.VECTOR_STORE_BUCKET_ARN}/index/{index}"
    )

    existing = find_by_name(
        "list_knowledge_bases",
        "knowledgeBaseSummaries",
        name,
    )

    if existing:
        kb_id = existing["knowledgeBaseId"]
        print(f"Reusing Knowledge Base: {name} ({kb_id})")

        kb = agent.get_knowledge_base(
            knowledgeBaseId=kb_id
        )["knowledgeBase"]

        actual_storage = kb["storageConfiguration"]
        actual_vectors = actual_storage.get("s3VectorsConfiguration", {})

        if actual_storage.get("type") != "S3_VECTORS":
            raise RuntimeError(
                f"{name}: existing Knowledge Base does not use S3_VECTORS"
            )

        if actual_vectors.get("indexArn") != expected_index_arn:
            raise RuntimeError(
                f"{name}: existing index does not match expected index.\n"
                f"Expected: {expected_index_arn}\n"
                f"Actual:   {actual_vectors.get('indexArn')}"
            )

        actual_kb_config = kb["knowledgeBaseConfiguration"]
        actual_vector_config = actual_kb_config.get(
            "vectorKnowledgeBaseConfiguration", {}
        )

        if actual_vector_config.get("embeddingModelArn") != EMBED_MODEL_ARN:
            raise RuntimeError(
                f"{name}: existing embedding model does not match."
            )

    else:
        print(f"Creating Knowledge Base: {name}")

        response = agent.create_knowledge_base(
            name=name,
            roleArn=config.AGENTCORE_ROLE_ARN,
            knowledgeBaseConfiguration={
                "type": "VECTOR",
                "vectorKnowledgeBaseConfiguration": {
                    "embeddingModelArn": EMBED_MODEL_ARN,
                    "embeddingModelConfiguration": {
                        "bedrockEmbeddingModelConfiguration": {
                            "dimensions": 1024,
                            "embeddingDataType": "FLOAT32",
                        }
                    },
                },
            },
            storageConfiguration={
                "type": "S3_VECTORS",
                "s3VectorsConfiguration": {
                    "vectorBucketArn": config.VECTOR_STORE_BUCKET_ARN,
                    "indexArn": expected_index_arn,
                },
            },
        )

        kb_id = response["knowledgeBase"]["knowledgeBaseId"]

    wait_for_status(
        lambda: agent.get_knowledge_base(
            knowledgeBaseId=kb_id
        )["knowledgeBase"]["status"],
        {"ACTIVE"},
        f"{name} activation",
    )

    return kb_id


def get_or_create_data_source(kb_id, name, prefix):
    """Reuse an existing data source or create it."""
    expected_bucket_arn = f"arn:aws:s3:::{config.POLICY_BUCKET}"

    existing = find_by_name(
        "list_data_sources",
        "dataSourceSummaries",
        name,
        knowledgeBaseId=kb_id,
    )

    if existing:
        ds_id = existing["dataSourceId"]
        print(f"Reusing data source: {name} ({ds_id})")

        ds = agent.get_data_source(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id,
        )["dataSource"]

        actual_config = ds["dataSourceConfiguration"]
        actual_s3 = actual_config.get("s3Configuration", {})

        if actual_config.get("type") != "S3":
            raise RuntimeError(f"{name}: existing source is not S3")

        if actual_s3.get("bucketArn") != expected_bucket_arn:
            raise RuntimeError(
                f"{name}: existing S3 bucket does not match."
            )

        if actual_s3.get("inclusionPrefixes") != [prefix]:
            raise RuntimeError(
                f"{name}: existing S3 prefix does not match.\n"
                f"Expected: {[prefix]}\n"
                f"Actual:   {actual_s3.get('inclusionPrefixes')}"
            )

    else:
        print(f"Creating data source: {name}")

        response = agent.create_data_source(
            knowledgeBaseId=kb_id,
            name=name,
            dataSourceConfiguration={
                "type": "S3",
                "s3Configuration": {
                    "bucketArn": expected_bucket_arn,
                    "inclusionPrefixes": [prefix],
                },
            },
        )

        ds_id = response["dataSource"]["dataSourceId"]

    wait_for_status(
        lambda: agent.get_data_source(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id,
        )["dataSource"]["status"],
        {"AVAILABLE"},
        f"{name} activation",
    )

    return ds_id


def sync_knowledge_base(kb_id, ds_id, name):
    """Reuse an active ingestion job or start a new synchronization."""
    jobs = agent.list_ingestion_jobs(
        knowledgeBaseId=kb_id,
        dataSourceId=ds_id,
        maxResults=10,
    ).get("ingestionJobSummaries", [])

    active_job = next(
        (job for job in jobs if job["status"] == "IN_PROGRESS"),
        None,
    )

    if active_job:
        job_id = active_job["ingestionJobId"]
        print(f"Reusing active ingestion job: {job_id}")

    else:
        print(f"Starting ingestion: {name}")

        response = agent.start_ingestion_job(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id,
        )

        job_id = response["ingestionJob"]["ingestionJobId"]

    status = wait_for_status(
        lambda: agent.get_ingestion_job(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id,
            ingestionJobId=job_id,
        )["ingestionJob"]["status"],
        {"COMPLETE"},
        f"{name} ingestion",
    )

    job = agent.get_ingestion_job(
        knowledgeBaseId=kb_id,
        dataSourceId=ds_id,
        ingestionJobId=job_id,
    )["ingestionJob"]

    stats = job.get("statistics", {})

    print(f"  Ingestion job: {job_id}")
    print(f"  Status: {status}")
    print(
        "  New documents indexed:",
        stats.get("numberOfNewDocumentsIndexed", 0),
    )
    print(
        "  Modified documents indexed:",
        stats.get("numberOfModifiedDocumentsIndexed", 0),
    )
    print(
        "  Failed documents:",
        stats.get("numberOfFailedDocuments", 0),
    )

    if stats.get("numberOfFailedDocuments", 0) > 0:
        raise RuntimeError(
            f"{name}: ingestion completed with failed documents. "
            "Inspect the ingestion job details before proceeding."
        )


def main():
    print("=" * 65)
    print("NovaMart Knowledge Base Provisioning")
    print("=" * 65)
    print(f"Account: {config.ACCOUNT_ID}")
    print(f"Region:  {config.AWS_REGION}")
    print(f"Bucket:  {config.POLICY_BUCKET}")

    results = {}

    for env_key, name, prefix, index in KBS:
        print(f"\n{'-' * 65}")
        print(f"Processing: {name}")
        print(f"Policy prefix: {prefix}")
        print(f"Vector index:  {index}")

        kb_id = get_or_create_knowledge_base(name, index)

        ds_id = get_or_create_data_source(
            kb_id,
            f"{name}-docs",
            prefix,
        )

        sync_knowledge_base(kb_id, ds_id, name)

        results[env_key] = kb_id

    print(f"\n{'=' * 65}")
    print("Knowledge Base provisioning completed.")
    print("=" * 65)

    print("\nAdd or update these entries in .env:")
    for key, value in results.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
