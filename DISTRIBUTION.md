# WikiAtlas data distribution — honest design (2026-12-29)

Goal: the corpora survive one machine/account, Anna's-Archive-style, without
abusing a host into deleting them. Code + manifests live in git; bulk data
lives in dataset/release storage, checksummed, in <2 GiB shards.

## What the hosts actually allow (checked 2026-12-29)

### GitHub
- Plain git: files >100 MiB blocked; repos ideally <1 GB, strongly
  recommended <5 GB. A 5 GB-per-repo DB in git history is against guidance.
- Git LFS (Free): 2 GB/file, but only **10 GiB storage + 10 GiB bandwidth
  per account** (not per repo). Five repos do not multiply the quota.
- Release assets: **each file <2 GiB, up to 1,000 assets/release, no stated
  total-size or bandwidth limit** (GitHub Docs, "About releases"). This is
  the only GitHub route that fits multi-GB data.
- Acceptable Use: GitHub may throttle/suspend for "significantly excessive"
  bandwidth or delete repos placing "undue strain" on infrastructure.
  Splitting one database across ~5 repos specifically to evade size guidance
  is exactly the pattern that risks account-level action — and it is not
  decentralized: one account, one company, one takedown kills all five.

### Hugging Face
- Built for datasets: free public storage is "best-effort", private 100 GB
  free; no per-repo size limit; <100k files/repo recommended; Parquet/Xet
  deduplication; streaming without full download.
- `omarkamali/wikipedia-monthly` (CC-BY-SA-4.0, checked via HF API
  2026-12-29): 341+ languages, clean Parquet, monthly. Clean text is
  ~30–40% smaller than Wikimedia XML.bz2 — fa 0.97 GB (20260501 export),
  zh 2.37 GB (20260301), en 15.2 GB (20260501), simple 0.23 GB (20260301).
  Trade-off: exports lag Wikimedia (latest seen May 2026 vs Dec 2026 dumps)
  and it is a third party's pipeline — verify counts before trusting.
- Own HF dataset (`imanbarati/wiki-atlas` or similar) needs the owner's HF
  account/token — not created here. It is the recommended primary mirror.

## Recommended layout (not 5 repos)

1. **Primary: one HF dataset** — Parquet/NDJSON.gz per language + dataset
   card with CC BY-SA 4.0 attribution, source dump date, counts, checksums.
   Streaming for en (15 GB clean) instead of storing it locally.
2. **Mirror: ONE GitHub data repo** (`wiki-atlas-data-1`) with release
   assets only (<2 GiB each): `fa-20261201` NDJSON.gz shards + manifest.
   Add zh/simple/en-titles releases as they are imported. Only create
   `wiki-atlas-data-2..5` if a single repo's releases genuinely become
   unmanageable — not to evade limits.
3. **Manifest in this repo** (`data-manifest.json`): every shard's repo,
   release tag, filename, bytes, sha256, article count, source dump URL +
   sha1, license. Any mirror can be verified/rebuilt from the manifest.
4. True decentralization later, if wanted: IPFS/Arweave/torrents of the
   same checksummed shards — content addressing, not five GitHub repos.

## Shard rules
- Shard = importer NDJSON shard (50k articles), gzip -9. Largest fa shard
  gzips well under 2 GiB; no shard splitting needed at current sizes.
- SQLite FTS indexes are derived data: do not mirror them (rebuild from
  NDJSON with `scripts/import_dump.py` logic / future rebuild script).
  fa index alone is ~7.3 GB — mirroring it would triple storage for nothing.
- Every record already carries `url` + `license: CC BY-SA 4.0` for
  attribution. Keep source corpora labeled/separate; never blend licenses.

## Corpus sizes (Wikimedia 20261201, dumps.wikimedia.org)
| Corpus | Raw dump | Articles | Local NDJSON+FTS |
|---|---|---|---|
| fa (done) | 1.63 GB multistream | 1,116,959 | ~11 GB (index 7.3 GB) |
| zh (done) | 3.47 GB articles | 1,568,460 | 17 GB (index 12 GB, 32 shards) |
| simple | 0.36 GB articles | 286,913 | 1.8 GB (index 1.3 GB) |
| en titles (ns0) | 0.11 GB | 19,399,829 titles incl. redirects | title-only index |
| en full (skipped) | 26.0 GB articles | ~7M | use HF streaming (15.2 GB clean) instead |
