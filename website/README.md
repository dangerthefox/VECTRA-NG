# VECTRA-NG Website

Static product site for VECTRA-NG. It is intentionally dependency-free: HTML, CSS, and vanilla JavaScript.

## Preview locally

From the repository root:

```powershell
python -m http.server 8000 --directory website
```

Open http://localhost:8000.

## Publishing

The site is prepared for GitHub Pages deployment through the repository workflow. Once the website branch is reviewed and merged, enable **Settings → Pages → Build and deployment → GitHub Actions** in the repository.

The download button links to GitHub Releases. It detects the latest published release at runtime; if no release exists, it clearly directs visitors to the releases page and states that no stable release is available. Do not publish an installer link until a tested build has been attached to a GitHub Release.

## Updating the site

- Main page: `index.html`
- Visual design: `assets/site.css`
- Release lookup and mobile navigation: `assets/site.js`
- Brand assets: `assets/*.svg`
