use std::collections::BTreeSet;
use std::path::Component;
use std::path::Path;
use std::process::Command;

use crate::revocation::parse_revocations;

const TRUSTED_ROOT_PATH: &str = "distribution/trusted-root.json";
const REVOCATIONS_PATH: &str = "revocations/revocations.json";

pub(crate) enum TrustedRootChange {
    Reject,
    AllowReviewedRotation,
}

pub(crate) fn check_release_history(
    repository_root: &Path,
    base_revision: &str,
    trusted_root_change: TrustedRootChange,
) -> Result<(), String> {
    require_revision(repository_root, base_revision)?;
    let changed = changed_paths(repository_root, base_revision)?;
    let mut changed_version_roots = BTreeSet::new();
    for path in &changed {
        if let Some(version_root) = plugin_version_root(path)? {
            changed_version_roots.insert(version_root);
        }
    }
    for version_root in changed_version_roots {
        if path_exists_at_revision(repository_root, base_revision, &version_root)? {
            return Err(format!(
                "published Plugin version '{version_root}' is immutable; create a new SemVer directory"
            ));
        }
    }
    if changed.contains(TRUSTED_ROOT_PATH)
        && matches!(trusted_root_change, TrustedRootChange::Reject)
    {
        return Err(
            "trusted root changes require the reviewed trust-root-rotation release path".into(),
        );
    }
    require_append_only_revocations(repository_root, base_revision)?;
    println!("release history preserves immutable versions and append-only revocations");
    Ok(())
}

fn require_revision(repository_root: &Path, revision: &str) -> Result<(), String> {
    let object = format!("{revision}^{{commit}}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["cat-file", "-e", &object])
        .output()
        .map_err(|error| format!("git cannot verify base revision: {error}"))?;
    if output.status.success() {
        Ok(())
    } else {
        Err("base revision is unavailable; fetch full PR history before checking".into())
    }
}

fn changed_paths(repository_root: &Path, base_revision: &str) -> Result<BTreeSet<String>, String> {
    let range = format!("{base_revision}...HEAD");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["diff", "--name-only", "-z", &range, "--"])
        .output()
        .map_err(|error| format!("git cannot inspect release changes: {error}"))?;
    if !output.status.success() {
        return Err("git cannot inspect release changes".into());
    }
    output
        .stdout
        .split(|byte| *byte == 0)
        .filter(|path| !path.is_empty())
        .map(|path| {
            std::str::from_utf8(path)
                .map(str::to_owned)
                .map_err(|_| "changed path is not portable UTF-8".to_owned())
        })
        .collect()
}

fn plugin_version_root(path: &str) -> Result<Option<String>, String> {
    let components = Path::new(path).components().collect::<Vec<_>>();
    if !matches!(components.first(), Some(Component::Normal(value)) if value.to_str() == Some("plugins"))
    {
        return Ok(None);
    }
    if components.len() < 4 {
        return Err(format!(
            "Plugin change '{path}' is outside a version directory"
        ));
    }
    let segments = components[..4]
        .iter()
        .map(|component| match component {
            Component::Normal(value) => value
                .to_str()
                .map(str::to_owned)
                .ok_or_else(|| "Plugin path is not portable UTF-8".to_owned()),
            _ => Err("Plugin path is not canonical".to_owned()),
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok(Some(segments.join("/")))
}

fn path_exists_at_revision(
    repository_root: &Path,
    revision: &str,
    path: &str,
) -> Result<bool, String> {
    let object = format!("{revision}:{path}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["cat-file", "-e", &object])
        .output()
        .map_err(|error| format!("git cannot inspect published version history: {error}"))?;
    Ok(output.status.success())
}

fn require_append_only_revocations(
    repository_root: &Path,
    base_revision: &str,
) -> Result<(), String> {
    let object = format!("{base_revision}:{REVOCATIONS_PATH}");
    let output = Command::new("git")
        .arg("-C")
        .arg(repository_root)
        .args(["show", &object])
        .output()
        .map_err(|error| format!("git cannot read prior revocations: {error}"))?;
    if !output.status.success() {
        return Err("prior revocations source is unavailable".into());
    }
    let previous = parse_revocations(&output.stdout)?;
    let current = crate::revocation::read_revocations(&repository_root.join(REVOCATIONS_PATH))?;
    if !previous.is_subset(&current) {
        return Err(
            "revocations are append-only and an existing exact tombstone was removed".into(),
        );
    }
    Ok(())
}

#[cfg(test)]
#[path = "history_tests.rs"]
mod tests;
