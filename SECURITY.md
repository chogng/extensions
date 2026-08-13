# Security Policy

不要在公开 Issue、PR 或提交中披露未修复漏洞、publisher private key、credential 或可利用细节。
使用 GitHub **Security → Report a vulnerability** 私下报告；入口不可用时联系 repository owner。

报告应包含 exact package ID、version、normalized digest、影响、复现前提、最小复现，以及是否需要
立即暂停发布或撤销。Marketplace 撤销以 `(id, version, digest)` 为单位，并保持 append-only durable
tombstone：

```bash
cargo run --locked -p marketplace-tool -- revoke . <package-id> <version>
```

Root private key 不得进入 GitHub。targets、snapshot、timestamp 或 publisher online key 疑似泄露时，
立即禁用发布 workflow，轮换受影响 role，发布更高 metadata version，并撤销攻击者可能签出的 exact
packages。完整操作顺序见 [`docs/publishing.md`](docs/publishing.md)。
