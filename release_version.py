"""RyoLume release names and explicit Windows Installer build numbers."""
from __future__ import annotations
import re

_NUMBER = r"(0|[1-9][0-9]{0,4})"
_BASE = r"[vV]?" + r"\.".join([_NUMBER] * 3)
_LEGACY = re.compile(_BASE + r"(?:-([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*))?")
_LONG = re.compile(_BASE + r"\." + _NUMBER + r"\.([0-9]{2})(alpha|beta|beat|rc|release)")
_STAGE = {"alpha": 0, "beat": 1, "beta": 1, "rc": 2, "release": 3}
_SHORT = re.compile(_BASE + r"\.([0-9]{2})(alpha|beta|beat|rc|release)?")

# Keep MSI ProductVersion strictly increasing within one UpgradeCode family.
# A provisional name alone must never produce an installable build.
_WINDOWS = {"0.4.0-preview.1": "0.4.1", "0.4.1": "0.4.2", "0.4.1.00release": "0.4.3", "0.4.1.01beta": "0.4.3", "0.4.1.02beta": "0.4.4", "0.4.1.03beta": "0.4.5", "0.4.1.04beta": "0.4.6", "0.4.1.05beta": "0.4.7", "0.4.1.06beta": "0.4.8", "0.4.1.07beta": "0.4.9", "0.4.2.00beta": "0.4.10", "0.4.2.01beta": "0.4.11", "0.4.2.02beta": "0.4.12", "0.4.2.03beta": "0.4.13", "0.4.2.04beta": "0.4.14", "0.4.2.05beta": "0.4.15", "0.4.2.06beta": "0.4.16", "0.4.2.07beta": "0.4.17", "0.4.2.08beta": "0.4.18", "0.4.3.00beta": "0.4.19", "0.4.3.06beta": "0.4.20", "0.4.3.07beta": "0.4.21", "0.4.3.08beta": "0.4.22", "0.4.3.09beta": "0.4.24", "0.4.3.11beta": "0.4.25", "0.4.3.12beta": "0.4.26", "0.4.3.13beta": "0.4.27", "0.4.3.14beta": "0.4.28"}


def version_key(tag):
    """Compare (base, extended edition, cycle, revision, stage, legacy suffix).

    Historical five-part names retain their ordering. The owner-selected
    short form .01beta / .01release orders by the two-digit revision, then
    lifecycle stage. A short-form revision follows historical extended previews.
    """
    if not isinstance(tag, str) or len(tag) > 80:
        return None
    short = _SHORT.fullmatch(tag)
    if short:
        a,b,c,revision,stage=short.groups()
        return (int(a),int(b),int(c),2,0,int(revision),_STAGE[stage or "release"],())
    extended = _LONG.fullmatch(tag)
    if extended:
        a, b, c, revision, cycle, stage = extended.groups()
        return (int(a), int(b), int(c), 1, int(cycle), int(revision), _STAGE[stage], ())
    match = _LEGACY.fullmatch(tag)
    if not match:
        return None
    a, b, c, pre = match.groups()
    suffix = tuple((0, int(x)) if x.isdigit() else (1, x.lower()) for x in pre.split(".")) if pre else ()
    return (int(a), int(b), int(c), 0, 0, 0, 0 if pre else _STAGE["release"], suffix)


def preview_version(key):
    return key[6] != _STAGE["release"]


def is_beta_build(version):
    return bool(version_key(version) and version.casefold().endswith("beta"))

def installer_family(version):
    if not version_key(version):raise ValueError("Invalid installer version")
    minor=".".join(version.lstrip("vV").split(".")[:2])
    # Retain the historical stable family/UpgradeCode. Beta is independent.
    return "RyoLume "+minor+(" Beta" if is_beta_build(version) else " Preview")

def installer_display_family(version):
    # Only UI-facing shortcuts and menu folder use the new brand. Keep the
    # historical family above for upgrade/component identity and install paths.
    return installer_family(version).replace("RyoLume ","LumeGlide ",1)


def installer_registry_key(version):
    if not version_key(version):raise ValueError("Invalid installer version")
    minor=".".join(version.lstrip("vV").split(".")[:2])
    return "Software\\RyoLume\\"+("Beta" if is_beta_build(version) else "Preview")+minor

def installer_version(version):
    if version not in _WINDOWS:
        raise ValueError("Allocate a unique increasing MSI ProductVersion before packaging")
    return _WINDOWS[version]
