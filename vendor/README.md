# Offline renderer assets

The desktop builds use unmodified UMD bundles from the npm registry. No CDN, remote fonts, images or runtime downloads. The build ships the original license files.

- [markdown-it 15.2.0](https://registry.npmjs.org/markdown-it/-/markdown-it-15.2.0.tgz) (MIT), dist/browser/markdown-it.umd.min.js
  - SHA-512 archive integrity VNZbudCJJe79woBxhGjMtsUuJ3tyh+G7hG0HQRv5QpXx0CgoprqUuGsgeFPF5SjDe1IREN5OchFqx9YWVLk3NQ==
  - SHA-256 bundled asset 4e22618f13a4e5ed03233c744cc7f4fbf39fb37904af7afed1828cf4329e3cbc
- [katex 0.19.1](https://registry.npmjs.org/katex/-/katex-0.19.1.tgz) (MIT), dist/katex.min.js
  - SHA-512 archive integrity jG8uKntjSEcm2EpQOh0XturpPuuC9r3Sq5HLHdsFdWZT27E672SF19QEi+of0/YeOy15lDgRhKvr5614uRrEfA==
  - SHA-256 bundled asset fa140498b8cfc8302cbe5e7cb1bdbc1f952bc38b3fa258ede09e73edbf9a74bc

Additional licenses for modules bundled inside markdown-it, identified from its UMD source map. Version numbers here identify the license copies, within the dependency ranges declared by the publisher.

- [mdurl 2.1.0](https://registry.npmjs.org/mdurl/-/mdurl-2.1.0.tgz) in mdurl.LICENSE.txt
- [entities 8.1.0](https://registry.npmjs.org/entities/-/entities-8.1.0.tgz) in entities.LICENSE.txt
- [uc.micro 3.0.0](https://registry.npmjs.org/uc.micro/-/uc.micro-3.0.0.tgz) in uc.micro.LICENSE.txt
- [linkify-it 6.1.2](https://registry.npmjs.org/linkify-it/-/linkify-it-6.1.2.tgz) in linkify-it.LICENSE.txt
- [punycode.js 2.3.1](https://registry.npmjs.org/punycode.js/-/punycode.js-2.3.1.tgz) in punycode.js.LICENSE.txt

## Office and image input

The Windows build pins the wheels and SHA-256 hashes in tools/windows/document-wheels.json. See the installed distributions for Pillow (MIT-CMU), python-docx (MIT), lxml (BSD and accompanying library notices), defusedxml (PSF), openpyxl and et-xmlfile (MIT). The latter two wheels omit their full license texts. Their source archive notices and source hashes accompany this file in licenses, including the Python license notice for et_xmlfile.
