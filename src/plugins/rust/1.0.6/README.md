# Rust Language Support

Rust completions, diagnostics, and navigation with rust-analyzer.

On first use, Ash checks for a working rust-analyzer and downloads a verified build for this platform if needed. The Rust toolchain is installed separately.

Ash selects the native executable using its platform and download policy. Other Node hosts can launch the server through this package when the executable is available on PATH.

The IDE and Agent Window share an installation in the same App Server profile. Open a matching file to use the enabled server.
