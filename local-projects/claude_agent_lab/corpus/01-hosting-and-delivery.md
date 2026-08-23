# Hosting and content delivery

The portfolio site is a static bundle. There is no application server, no
build step, and no runtime rendering — the browser receives the same HTML that
sits in the repository.

## Storage and edge

Content lives in a private S3 bucket. The bucket has AES256 server-side
encryption enabled and all four public-access block settings turned on, so it
is not reachable directly over the internet. CloudFront sits in front of it
and is the only thing allowed to read from the bucket, using **Origin Access
Control** (OAC) rather than the older Origin Access Identity mechanism.

**Origin Shield** is enabled on the distribution. It adds an extra caching
layer in front of the origin, so cache misses from many edge locations
collapse into a single origin request instead of a stampede.

The implementation wraps a third-party module,
`SPHTech-Platform/s3-cloudfront-static-site/aws`, rather than assembling the
bucket, distribution, and policies by hand.

## TLS certificate

HTTPS uses an ACM certificate validated by DNS against a Route53 hosted zone,
which is looked up with a `data.aws_route53_zone` block rather than being
created by this configuration. The certificate and validation records are
defined in `acm.tf` and `dns.tf`.

**CloudFront requires its certificate to live in `us-east-1`**, regardless of
where the rest of the stack is deployed. That single constraint is the reason
the root Terraform configuration declares a second AWS provider under the
alias `aws.us-east-1` and threads it into the static-site module. Without the
aliased provider, the certificate would be created in the default region and
CloudFront would refuse to attach it.

## Consequence for deployments

Because the bucket is the source of truth and CloudFront caches aggressively,
uploading new files is not enough to make them visible. Every content deploy
has to be followed by a CloudFront invalidation, or visitors keep getting the
previously cached objects until they expire naturally.
