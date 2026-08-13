# Security Policy

不要在公开 Issue、PR 或提交中披露未修复漏洞、publisher private key、credential 或可利用细节。

请使用 GitHub repository 的 **Security → Report a vulnerability** 私下报告；如果该入口不可用，
直接联系 repository owner。报告应包含：

- 受影响的 exact Plugin ID、version 和 normalized package digest；
- 影响、复现前提与最小复现；
- 是否需要立即停止发布或撤销 package；
- 已知的修复或缓解措施。

Marketplace 撤销以 exact `(id, version, digest)` 为单位。发现恶意或有漏洞的已发布包时，维护者应
先停止新的发布操作，再更新 `revocations/revocations.json`，生成新的顶层 TUF metadata，并验证
Zeta 将撤销持久化为 durable tombstone。

维护者应使用 `cargo run --locked -p marketplace-tool -- revoke . <plugin-id> <version>` 写入 exact
digest，并保持 tombstone append-only；完整顺序见 [`docs/publishing.md`](docs/publishing.md)。

TUF root 私钥不得进入 GitHub。targets、snapshot、timestamp 或 publisher 在线密钥疑似泄露时，
立即禁用发布 workflow 并按 [`docs/publishing.md`](docs/publishing.md) 的职责边界执行轮换与撤销。
