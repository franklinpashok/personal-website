# Serverless Document AI pipeline

An event-driven pipeline that summarises and extracts structured data from
documents, defined in the `modules/base/document_ai` Terraform module.

## Flow

1. A file is uploaded to a private S3 "dropzone" bucket.
2. The `s3:ObjectCreated` event fires.
3. That event invokes a Lambda function named `ProcessAIDocument`, written in
   Python and running on the **Python 3.12** runtime.
4. The Lambda calls **Amazon Bedrock** using the `converse` API against
   **Claude 3 Haiku** (`anthropic.claude-3-haiku-20240307-v1:0`) in the
   `us-east-1` region, asking it to summarise the document and extract fields.
5. The model's answer is written to a **DynamoDB** table named
   `DocumentAnalysisResults`, whose hash key is `DocumentId`.

There is no queue and no orchestrator in between — the S3 event notification
invokes the function directly.

## Deployment mechanics

The Lambda source lives at `template/lambda_function.py` inside the module. It
is zipped at plan time by an `archive_file` data source, and the resulting
`source_code_hash` is what tells Terraform the function changed. Practical
consequence: **editing that one `.py` file is enough to redeploy the
function** on the next apply — you do not build or upload an artifact by hand.

## Known handling detail

S3 event notifications deliver object keys URL-encoded, so a file named
`quarterly report.pdf` arrives as `quarterly+report.pdf`. The handler uses
`urllib.parse` to decode the key before fetching the object. Skipping that
step produces a `NoSuchKey` error on any filename containing a space or a
non-ASCII character.
