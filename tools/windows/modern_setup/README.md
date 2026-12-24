# LumeGlide modern Windows setup

The optional `Setup.exe` wraps the **same** versioned MSI used for legacy installations and in-app updates. It does not introduce a second install identity, runtime, service, or profile. The original MSI remains available. The executable contains the MSI bytes and an expected SHA-256, verifies those bytes before invoking Windows Installer, and displays real Windows Installer progress records. It requests cancellation through the Windows Installer external UI callback; it does not kill an active process or pretend that a failed transaction succeeded. An existing registered installation retains its path. A fresh installation requires an empty directory. It never sends personal information or model requests and is not a code-signing workaround.

Build with `python tools/windows/modern_setup/build_setup.py --msi <verified-msi> --sha256 <verified-sha256> --output <new-setup-exe>`. Do not publish the wrapper until the exact payload has passed the standard package gate, the embedded bytes have been verified, and an isolated installation/cancellation/upgrade lifecycle has been tested. No trusted signature is claimed.

The native wizard embeds the exact checked-in application wordmark SVG as a second resource. It traces the M/L/Q/C geometry in arc-length order (1950 ms), stamps the two stars only after completing both connected orbit strokes, then displays the moving rail highlight. Preparation, actual installation, cancellation and result controls are independent of these visuals. A 240 ms snapshot transition only interpolates the adjacent real UI; it does not synthesize progress or claim completion before Windows Installer and installed-file verification. Windows client-area animation preference disables signature writing, rail movement and page transitions. The controls retain native keyboard focus and are usable even during the brand animation.

Implementation references (Windows Installer API, Microsoft Learn):
- https://learn.microsoft.com/en-us/windows/win32/msi/parsing-windows-installer-messages
- https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msisetexternaluirecord
- https://learn.microsoft.com/en-us/windows/win32/msi/returning-values-from-an-external-user-interface-handler
- https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msiinstallproductw
