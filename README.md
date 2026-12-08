# Calerie.ai — Open Source Personal Longevity Super Intelligence (PLSI + Forkcast)

**100% local on your own device. Total privacy and ownership over your health data.**

This bundle ships **two integrated local apps** wired together out of the box:

1. **PLSI** (`http://127.0.0.1:8097`) — Calculates your **Biological Age (PhenoAge)** from routine Quest/Labcorp blood-work PDFs, tracks trends across blood draws, runs before-and-after self-experiments, pulls peer-reviewed **PubMed** studies, and optionally chats privately via **Ollama**.
2. **Forkcast** (`http://127.0.0.1:8098`) — Your private daily **steps, exercise, weight, supplements, and meal macro/micronutrient tracker** (with USDA lookup, barcode scanning, and optional local meal-photo analysis). Automatically syncs straight into PLSI.

## 1-Line Install

### Mac / Linux
```bash
curl -fsSL https://raw.githubusercontent.com/iamflipse/calerie-suite/main/install.sh | bash
```

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/iamflipse/calerie-suite/main/install.ps1 | iex
```

### What the Installer Does Automatically
- Downloads **PLSI + Forkcast** into `~/calerie-suite` with an isolated Python environment.
- **Checks your device’s RAM** and automatically selects the right optional local Ollama model (`<8 GB`: Core mode, no AI needed · `8–15 GB`: `llama3.2:3b` · `16–31 GB`: `qwen2.5:7b` · `32+ GB`: `qwen2.5:14b`).
- Starts **PLSI (`:8097`)** and **Forkcast (`:8098`)** already linked together, and opens your browser.

## Daily Launch (After Install)
```bash
~/calerie-suite/start.sh
```

## Privacy & Limits
- Everything stays strictly on your own device — zero cloud accounts, zero third-party data sharing.
- Not medical advice — review medical decisions with your clinician.
