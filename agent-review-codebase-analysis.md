# AI Agent Review System — Codebase Analysis & Development Specification

**Date:** February 18, 2026
**Codebase:** `W:\OCA Processing`
**Purpose:** Identify all development work necessary to implement a two-tier AI agent review system that replaces manual human verification of OCR-extracted donation records.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Current System Architecture](#2-current-system-architecture)
3. [Detailed API Cost Projections](#3-detailed-api-cost-projections)
4. [New Components to Build](#4-new-components-to-build)
5. [Existing Code Modifications](#5-existing-code-modifications)
6. [Infrastructure Gaps](#6-infrastructure-gaps)
7. [Database Changes](#7-database-changes)
8. [Integration Points](#8-integration-points)
9. [Security & PCI Considerations](#9-security--pci-considerations)
10. [Critical Decisions Before Development](#10-critical-decisions-before-development)
11. [Recommended Build Order](#11-recommended-build-order)
12. [Files Summary](#12-files-summary)
13. [Verification & Testing Plan](#13-verification--testing-plan)

---

## 1. Executive Summary

### Problem

The OCA donation processing system currently requires two human reviewers to manually verify every OCR-extracted record (~5,000/week, scaling to 25,000+). At ~$7,200/month in labor, this is the most expensive and slowest part of the pipeline.

### Proposed Solution

A two-tier AI agent system:
- **Agent 1 (Haiku 4.5):** Field-by-field verification of OCR output against source scan images. Runs on ALL records.
- **Agent 2 (Sonnet 4.5):** Contextual analysis incorporating donor history. Runs ONLY on records flagged by Agent 1 (~5-10% of volume).

Only flagged records route to a single human reviewer.

### Projected Impact

| Configuration | Monthly Cost | Savings vs Current |
|--------------|-------------|-------------------|
| Current: 2 human reviewers | $7,217 | — |
| 1 human reviewer + AI agents (optimized) | ~$3,685 | **49%** |
| Full AI + human spot-checks | ~$85 | **99%** |

### Feasibility Assessment

The existing codebase already has:
- A working Anthropic API integration for OCR (Claude 3.7 Sonnet via `requests.post()`)
- Image processing with PIL/OpenCV (base64 encoding, cropping, bounding boxes)
- Fernet encryption/decryption for PII fields
- MongoDB operations for record CRUD
- Donor lookup by `constid` with fuzzy matching
- A CLI-based review interface with Rich panels and PySide6 image viewer

The agent system can be built as an **additive layer** on top of the existing architecture — the core scan processing and review workflows remain intact. The primary development effort is a new `agent_review_service.py` module (~500-800 lines) plus modifications to 5 existing files.

---

## 2. Current System Architecture

### Technology Stack

| Component | Technology | Key Files |
|-----------|-----------|-----------|
| Language | Python 3.x | All `.py` files |
| Database | MongoDB Atlas (serverless) via PyMongo 4.10.1 | `mongo_utils.py` |
| OCR | Claude 3.7 Sonnet via raw `requests.post()` | `new_process_scans.py` |
| Image processing | OpenCV (`cv2`), PIL/Pillow | `new_process_scans.py`, `scan_utils.py` |
| Terminal UI | Rich library (panels, tables, colors) | `oca_batch_processing.py` |
| Image viewer | PySide6 (Qt) | `view_image.py` |
| Config | TOML | `config_data/OCA.toml`, `config_data/donation_prompts.toml` |
| Encryption | Fernet (symmetric) | `encryption_utils.py` |
| Voice input | Whisper API | `voice_to_text.py` |
| Parallelism | `multiprocessing.Process` | `new_process_scans.py` |
| Entry point | `OCA.bat` → Python CLI | `oca_batch_processing.py` |

### Database Structure

- **Database:** `OCA`
- **Primary collection:** `batchData` — stores all donation records (~86 fields each)
- **Supporting collections:** `batch_id_info`, new donors collection
- **No separate reviews collection** — review state tracked inline via `who_edited` field

### Record Schema (86+ fields)

**Donor fields:** `constid`, `first`, `middle`, `last`, `title`, `suffix`, `address1`, `address2`, `city`, `state`, `zip`, `phone`, `email`

**Payment fields:** `amount`, `cc_num`, `cc_exp`, `cvv`, `cc_name`, `cc_type`, `chk_num`, `chk_date`, `gftype`, `gfpaymeth`, `payment_method`

**Batch/admin fields:** `batch`, `batch_id`, `appeal`, `parish`, `package`, `scanDate`, `dateReceived`, `depositDate`

**OCR fields:** `ocr_chk_amt`, `ocr_donation_amt`, `ocr_chk_written_amt`

**Image references:** `formFront`, `formBack`, `checkFront`, `checkBack` — filenames referencing `scans/archive/{batch_id}/`

**Review fields:** `who_edited`, `reviewed`, `review`, `misc5` (edit time in seconds), `date_complete`

### Encrypted Fields (21 columns, Fernet symmetric)

`first`, `middle`, `last`, `amount`, `ocr_chk_amt`, `ocr_donation_amt`, `ocr_chk_written_amt`, `phone`, `address1`, `address2`, `city`, `state`, `zip`, `email`, `cc_name`, `cc_type`, `cvv`, `cc_num`, `cc_exp`, `note`

### Current OCR Pipeline (`new_process_scans.py`, 5,442 lines)

```
Scanner → .bmp files → scans/ directory
    ↓
scan_utils.convert_bmp_to_png() — BMP→PNG with cv2.threshold()
    ↓
encode_image_to_base64() — PNG to base64  [line 1052]
    ↓
extract_data_from_image() — Anthropic API call  [line 1062]
    POST https://api.anthropic.com/v1/messages
    Model: claude-3-7-sonnet-20250219
    Headers: x-api-key, anthropic-version: 2023-06-01
    Retry: exponential backoff, max 7 retries, handles 429/529/5xx
    ↓
retrieve_data() — Parses key::VALUE response format
    ↓
Donor matching via fuzzy search against master donor CSV
    ↓
Record assembled into pandas DataFrame (~86 fields)  [lines 750-836]
    ↓
encrypt_sensitive_fields() — Fernet encrypts 21 columns
    ↓
load_dataframe_into_mongodb() — inserts into batchData  [line 121]
    ↓
Post-processing: email notification, archive scans, Trello card
```

**OCR prompts** are defined in `config_data/donation_prompts.toml` with type-specific templates:
- `payment_a_side_prompt` — payment forms (donor info, amounts)
- `check_a_side_prompt` — checks (name/address, amount, date, check number)
- `oca_a_side_donation_prompt` — OCA donation forms (package code, donor ID, pledge info)
- `oca_b_side_donation_prompt` — form backs (**extracts credit_card_number, exp_date**)
- `capital_campaign_b_side_donation_prompt` — campaign form backs (**extracts credit_card_number**)
- `oca_cc_upper_prompt` — CC forms (**extracts credit_card_number**)
- Plus: `capital_a_side_prompt`, `misc_form_prompt`, `cc_donor_info_prompt`, etc.

### Current Human Review Workflow

- **Trigger:** Manual — reviewer selects batch number from CLI menu option "2) Perform data entry for a batch"
- **Queue:** `get_batches_with_empty_who_edited()` queries for records where `who_edited == ""`
- **Display:** Rich terminal panels showing all fields + PySide6 window showing form/check images side-by-side via `display_combined_images()`
- **Editing:** Reviewers enter field numbers (1-91) to edit specific fields; voice input supported for names/addresses (v6, v7, v9, v11, v80)
- **Save:** Press 'S' → `update_record()` saves to MongoDB, appends username to `who_edited`
- **Multiple reviewers:** Names comma-appended: `"ASHLEY, ERIC, DONNIE"`
- **Edit tracking:** `EditTracker` class maintains original vs edited DataFrames, tracks adds/changes
- **No formal status enum** — relies solely on `who_edited` being empty vs populated

### Donor History Capability

- **Master donor file:** `config_data/final_master_donor_2025-02-14.csv` loaded into memory via `DonorData` class
- **New donors:** Separate MongoDB collection, merged at runtime
- **Donor ID format:** `constid` — parish-based (e.g., `3-77-000189`), new donors get `NW-2025D-####`
- **Gift history lookup:** `find_all_gift_ids_for_donor()` in `mongo_utils.py` (line 6067) queries `batchData` by `constid`
- **Search capabilities:** fuzzy name, address, phone, email matching in `donor_utils.py`
- **No dedicated donor history collection** — must aggregate from `batchData`

### Existing AI/Automation Integrations

1. **Anthropic Claude** — OCR extraction (Claude 3.7 Sonnet). API key in `OCA.toml`. A `run_v4_extraction` flag exists but is set to `false`.
2. **Azure Computer Vision** — Fallback OCR for specific fields
3. **OpenAI GPT-4** — Gender detection from names (`open_ai_test.py`)
4. **Whisper** — Voice-to-text during review (`voice_to_text.py`)

---

## 3. Detailed API Cost Projections

### Token Breakdown Per Record

**Agent 1 (Haiku 4.5) — Field Verification, runs on ALL records:**

| Component | Tokens | Notes |
|-----------|--------|-------|
| System prompt | ~500 | Field comparison instructions + JSON output schema |
| Scan image (full size: 1500x2000) | ~4,000 | `(1500 x 2000) / 750 = 4,000 tokens` |
| Scan image (downscaled: 1000x1300) | ~1,733 | `(1000 x 1300) / 750 = 1,733 tokens` — **57% savings** |
| Record JSON (~15 relevant fields) | ~350 | Decrypted non-CC fields as JSON |
| **Total input (full size)** | **~4,850** | |
| **Total input (downscaled)** | **~2,583** | |
| Output (structured JSON verdict) | ~200 | Decision + per-field match results + reasoning |

**Agent 2 (Sonnet 4.5) — Contextual Review, runs on ~5-10% of records:**

| Component | Tokens | Notes |
|-----------|--------|-------|
| System prompt | ~800 | Detailed review instructions + anomaly patterns |
| Scan image (downscaled) | ~1,733 | Same preprocessed image |
| Record JSON | ~350 | Same record data |
| Donor history (5-10 prior gifts) | ~1,000 | Compact JSON summary of giving history |
| Agent 1 results | ~200 | Pass along Agent 1's field-level findings |
| **Total input** | **~4,083** | |
| Output (detailed analysis) | ~400 | Decision + contextual analysis + reasoning |

### Anthropic API Pricing (2026)

| Model | Input (per 1M tokens) | Output (per 1M tokens) |
|-------|----------------------|----------------------|
| Haiku 4.5 | $1.00 | $5.00 |
| Sonnet 4.5 | $3.00 | $15.00 |
| Prompt cache write | 1.25x input price | — |
| Prompt cache read | 0.1x input price | — |
| Batch API | 50% off all tokens | 50% off all tokens |

### Per-Record Cost Calculation

**Agent 1 (Haiku) — optimized (downscaled images + prompt caching):**

| Component | Tokens | Rate | Cost |
|-----------|--------|------|------|
| System prompt (cached read) | 500 | $0.10/MTok | $0.00005 |
| Image + record (input) | 2,083 | $1.00/MTok | $0.00208 |
| Output | 200 | $5.00/MTok | $0.00100 |
| **Agent 1 total per record** | | | **$0.00313** |

**Agent 1 (Haiku) — worst case (full-size images, no cache):**

| Component | Tokens | Rate | Cost |
|-----------|--------|------|------|
| All input | 4,850 | $1.00/MTok | $0.00485 |
| Output | 200 | $5.00/MTok | $0.00100 |
| **Agent 1 total per record** | | | **$0.00585** |

**Agent 2 (Sonnet) — optimized (downscaled images + prompt caching):**

| Component | Tokens | Rate | Cost |
|-----------|--------|------|------|
| System prompt (cached read) | 800 | $0.30/MTok | $0.00024 |
| Image + record + history + A1 results | 3,283 | $3.00/MTok | $0.00985 |
| Output | 400 | $15.00/MTok | $0.00600 |
| **Agent 2 total per record** | | | **$0.01609** |

### Monthly Cost Projections — Current Volume (21,650 records/month = ~5,000/week)

| Scenario | Agent 1 Cost | Agent 2 Cost | Monthly Total |
|----------|-------------|-------------|--------------|
| **Optimized:** Haiku all + Sonnet 5% flagged | $67.76 | $17.42 | **$85** |
| **Optimized:** Haiku all + Sonnet 10% flagged | $67.76 | $34.83 | **$103** |
| **Standard (no optimization):** Haiku all + Sonnet 5% | $126.65 | $17.42 | **$144** |
| **Standard:** Haiku all + Sonnet 10% flagged | $126.65 | $34.83 | **$162** |
| **Batch API (50% off):** Haiku all + Sonnet 5% | $33.88 | $8.71 | **$43** |

### Monthly Cost Projections — Scaled Volume (25,000+ records/week = 108,333/month)

| Scenario | Monthly Total |
|----------|--------------|
| **Optimized:** Haiku all + Sonnet 5% | **$427** |
| **Optimized:** Haiku all + Sonnet 10% | **$514** |
| **Batch API (50% off):** Haiku all + Sonnet 5% | **$214** |

### Cost Comparison vs Current Human Review

| Configuration | Monthly Cost | vs Current ($7,217/mo) |
|--------------|-------------|----------------------|
| Current: 2 human reviewers | $7,217 | baseline |
| 1 human reviewer + AI (optimized, 5% flag rate) | ~$3,685 | **-49%** |
| 1 human reviewer + AI (optimized, 10% flag rate) | ~$3,703 | **-49%** |
| Full AI + spot-check (optimized) | ~$85 | **-99%** |
| Full AI + spot-check (Batch API) | ~$43 | **-99%** |

*1 human reviewer estimated at $3,600/month ($20/hr x 41.5 hrs/week — handling only flagged records requires roughly half the current reviewer time)*

### Key Cost Optimization Levers

1. **Image downscaling** (1500x2000 to 1000x1300): 57% reduction in the largest cost component (image tokens). Must verify legibility is maintained for field verification.
2. **Prompt caching:** System prompt (500-800 tokens) read at 10% of input price on all but the first request per 5-minute window. With batch processing, virtually every request hits cache.
3. **Batch API** (Agent 2 only): 50% off all tokens. Since Agent 2 only processes flagged records and results can tolerate a 1-hour delay, this is recommended.
4. **Flag rate tuning:** The difference between 5% and 10% flag rate is ~$17/month at current volume — not significant. Optimize for accuracy over cost.

---

## 4. New Components to Build

### 4.1 Agent Review Service — `agent_review_service.py` (NEW FILE)

**Purpose:** Core orchestration module that pulls unreviewed records, constructs API payloads, calls the Anthropic API, parses responses, and writes results.

**What it does:**
- Queries MongoDB for records with `agent_review_status == "pending"`
- For each record: decrypts fields, fetches scan images from filesystem, constructs API request
- Calls Haiku 4.5 (Agent 1) for field verification
- Parses structured JSON response
- Writes result to new `agentReviews` collection
- Routes: PASS records to `agent_approved`, FLAG records to Agent 2 queue
- For flagged records: fetches donor history, calls Sonnet 4.5 (Agent 2)
- Routes: APPROVE to `agent_approved`, FLAG_FOR_HUMAN to human queue

**Key design decisions:**
- **SDK vs raw requests:** The existing OCR code uses raw `requests.post()` (see `new_process_scans.py` line 1139). The agent service should use the **official `anthropic` Python SDK** for prompt caching support, batch API access, and better error handling. The `anthropic` package is already listed in `requirements.txt`. Both approaches can coexist — no need to refactor existing OCR code.
- **Sync vs async:** Agent 1 should run synchronously (Haiku is fast, ~2-3 seconds/record). Agent 2 could use the Batch API for 50% cost savings since flagged records can tolerate delay.
- **Processing trigger:** Could be (a) automatic post-OCR in the scan pipeline, (b) a new CLI menu option, or (c) a scheduled Windows task. Recommend (b) initially for manual control during shadow mode.

**Estimated complexity:** HIGH (~500-800 lines)

**Existing code to reuse:**
- `extract_data_from_image()` pattern in `new_process_scans.py` line 1062 — API call structure, retry logic, error handling
- `encode_image_to_base64()` in `new_process_scans.py` line 1052 — image encoding
- `MongoDBDataUtil` connection pattern in `mongo_utils.py` line 57

### 4.2 Image Preprocessing Module — `image_redaction.py` (NEW FILE)

**Purpose:** Redact credit card regions from scan images before sending to the agent API; optionally downscale for token cost reduction.

**What it does:**
- Accepts a scan image path
- Applies coordinate-based black masking over CC number/CVV/expiration regions
- Optionally downscales image (1500x2000 to 1000x1300 = 57% token savings)
- Returns API-ready base64-encoded image

**Existing code to leverage:**
- `new_process_scans.py` line 4558: `crop_image_to_base64()` — percentage-based bounding box cropping with PIL
- `new_process_scans.py` line 4729: `create_bounding_boxes()` — physical region definitions for forms (CC area coordinates derivable from existing B-side crop regions)
- OpenCV (`cv2`) already imported and used for image processing throughout the codebase

**Key design decisions:**
- The B-side prompts in `donation_prompts.toml` (lines 125-163) currently request `credit_card_number::VALUE` and `exp_date::VALUE` — the agent does NOT need CC data, so entire B-side CC regions can be blacked out
- Form layout is consistent (standardized donation forms), so fixed-coordinate masking is viable
- Need separate mask coordinates per form type (OCA, capital campaign, payment, misc)

**Estimated complexity:** MEDIUM (~150-250 lines)

### 4.3 Agent Prompt Templates — `config_data/agent_prompts.toml` (NEW FILE)

**Purpose:** System prompts and output schemas for Agent 1 and Agent 2, following the existing TOML prompt pattern.

**Contents:**
- Agent 1 system prompt: field-by-field comparison instructions, JSON output schema, per-form-type field lists
- Agent 2 system prompt: contextual analysis instructions, donor history interpretation, anomaly pattern definitions, JSON output schema
- Configurable confidence thresholds

**Key design decisions:**
- **Output format:** The existing OCR uses `key::VALUE` text format (see `donation_prompts.toml`). The agents should use **structured JSON** for reliable parsing — a deliberate improvement over the existing pattern.
- **Prompt caching:** Include `cache_control: {"type": "ephemeral"}` on system prompts since they are identical across all records within a processing run.
- **Form-type variants:** Need separate prompts per form type (OCA, capital campaign, payment, misc, check) — matching the existing pattern in `donation_prompts.toml` which has 10+ form-specific prompts.

**Estimated complexity:** LOW for the file itself, but HIGH for iterating on prompt quality

### 4.4 Donor History Aggregation — `donor_history_utils.py` (NEW FILE)

**Purpose:** Aggregate donor giving history from `batchData` for Agent 2's contextual analysis.

**What it does:**
- Given a `constid`, queries all prior records from `batchData`
- Decrypts relevant fields (amount, fund, payment method) — NOT credit card fields
- Returns compact JSON summary: last 5-10 donations with amount, date, fund, payment method
- Identifies patterns: typical giving range, usual fund, usual payment method

**Existing code to leverage:**
- `mongo_utils.py` line 6067: `find_all_gift_ids_for_donor()` — already queries by constid
- `donor_utils.py`: `DonorData` class — constid-based lookups, fuzzy matching
- `encryption_utils.py`: `DataFrameEncryptor.decrypt_columns()` — for decrypting history records

**Key design decision:** Currently there is no dedicated donor history collection. Options:
- (a) Query `batchData` live each time — simple but slower for frequent donors
- (b) Maintain a materialized `donorHistory` collection — faster reads but adds write complexity
- **Recommendation:** Option (a) initially. The agent only processes flagged records (~5-10%), so query volume is low. Migrate to (b) if performance becomes an issue at scale.

**Estimated complexity:** MEDIUM (~200-300 lines)

### 4.5 Test Suite — `test_agent_review.py` (NEW FILE)

**Purpose:** Automated tests for agent system components.

**Coverage needed:**
- JSON response parsing and validation (malformed responses, missing fields)
- CC redaction verification (ensure no card data in processed images)
- `decrypt_for_agent()` — verify CC fields excluded, other fields decrypted
- Agent review status state transitions
- Cost calculation accuracy
- Donor history aggregation

**Note:** The existing codebase has no test framework. This would introduce `pytest` as a new dependency. Tests should cover only new agent code — do not retrofit tests to the existing codebase.

**Estimated complexity:** MEDIUM (~200-300 lines)

---

## 5. Existing Code Modifications

### 5.1 `new_process_scans.py` — Post-OCR Agent Integration

**Where:** Record template initialization + `output_columns` list

**What changes:**
- Add `agent_review_status` and `agent_review_id` to `output_columns` list (line 67)
- Initialize both fields in the record template (lines 750-836): `"agent_review_status": "pending"`, `"agent_review_id": ""`
- No other changes to this file — agent processing happens in the separate `agent_review_service.py` module

**Risk:** LOW — this is the 5,442-line production scan processing file, but changes are limited to adding 2 fields to 2 data structures. No logic changes.

### 5.2 `mongo_utils.py` — New Database Methods

**New methods to add on `MongoDBDataUtil` class:**
- `get_records_pending_agent_review()` — query batchData where `agent_review_status == "pending"`
- `update_agent_review_status(record_id, status, review_id)` — update status on donation record
- `insert_agent_review(review_doc)` — insert into new `agentReviews` collection
- `get_agent_review_for_record(record_id)` — fetch agent review for display in review UI
- `get_donor_history(constid, limit=10)` — fetch last N donations for a donor (decrypted)
- `get_agent_flagged_records()` — query records needing human review
- `get_agent_metrics(date_range)` — aggregate pass/flag/override rates for reporting

**Risk:** LOW — adding new methods to existing class, zero modification of existing methods. Follows the same `MongoClient` connection pattern used throughout the class.

### 5.3 `oca_batch_processing.py` — UI & Menu Changes

**Menu additions:**
- New option in main menu: "Run Agent Review" (manual trigger for agent processing)
- New option in Data Entry/Review menu: "Review Agent-Flagged Records"
- Modify "Show batches that need data entry" (option 1) to distinguish agent-flagged vs unreviewed records

**Review display changes:**
- `display_edit_information()` (line 3122): Add Rich panel showing agent decision, confidence score, per-field match results, and reasoning text
- `review_all_in_batch_number()` (line 3248): Fetch agent review data alongside record data when loading a flagged record
- Save logic: When human reviewer overrides an agent decision, record the override in `agentReviews` (decision, reviewer name, timestamp)

**Risk:** MEDIUM — this is the 4,818-line main application file. Changes to the review display and menu system must not break the existing workflow. The `EditTracker` and save logic are particularly sensitive.

### 5.4 `config_data/OCA.toml` — New Configuration

**New keys to add:**

```toml
# Agent Review Configuration
agent1_model = "claude-haiku-4-5-20251001"
agent2_model = "claude-sonnet-4-5-20250929"
agent1_max_tokens = 300
agent2_max_tokens = 600
agent_flag_threshold = 85
agent_batch_mode = false
agent_enabled = false
image_redaction_enabled = true
image_downscale = true
image_downscale_width = 1000
image_downscale_height = 1300
```

**Risk:** LOW — additive only.

### 5.5 `encryption_utils.py` — Selective Decryption with CC Masking

**New method on `EncryptionUtils` class:**
- `decrypt_for_agent(record, exclude_fields=["cc_num", "cvv", "cc_exp"])` — decrypts PII fields for agent consumption while either masking or completely excluding credit card fields
- CC number masking option: decrypt, keep first 6 + last 4 only (e.g., `4916-67XX-XXXX-5015`)

**Risk:** LOW — adds a new method, does not modify existing `decrypt_data()` or `encrypt_data()`.

---

## 6. Infrastructure Gaps

### 6.1 No Job Queue System

**Current:** Python `multiprocessing.Process` for parallel scan processing. No dedicated queue (no Bull, Celery, SQS, Redis).

**What's needed:** Agent processing needs reliable job management with retry capability, progress tracking, and failure handling.

**Options:**
- **(a) Extend `multiprocessing` pattern** — simplest, maintains current architecture, but no persistence or automatic retry
- **(b) Celery + Redis** — production-grade, but introduces significant new infrastructure for a Windows desktop app
- **(c) MongoDB-based queue** — use `agent_review_status` field as a state machine with polling loop

**Recommendation:** Option (c) for initial implementation. The `agent_review_status` field already acts as a state machine (`pending` → `agent_approved`/`agent_flagged` → `human_reviewed`). A simple polling loop in the agent service is sufficient for 5,000 records/week. Migrate to a dedicated queue system if scaling demands it.

### 6.2 No Structured Logging or Monitoring

**Current:** `print()` statements and file-based `log.txt`. No structured logging, no APM.

**What's needed:** Agent system requires an audit trail for every decision, cost tracking, and error diagnosis.

**Minimum viable approach:**
- Add Python `logging` module with JSON formatter to agent service
- Log every agent decision: record_id, decision, confidence, cost, latency, model used
- All decision data also stored in the `agentReviews` MongoDB collection for querying
- Build a CLI-based metrics report (consistent with the app's CLI-first design)

**Future consideration:** Sentry for error tracking, Grafana dashboard if the system moves to a server architecture.

### 6.3 No API Key Management

**Current:** All API keys stored in plaintext in `OCA.toml` (lines 37-46) — includes Anthropic, OpenAI, Azure, Whisper, and email credentials.

**What's needed:** The research specification recommends a secrets manager.

**Pragmatic approach:** For a Windows desktop app without CI/CD, a full secrets manager (AWS Secrets Manager, HashiCorp Vault) is overkill. Realistic options:
- **Minimum:** Move API keys to environment variables
- **Better:** Use Windows Credential Manager via the `keyring` Python library
- **Document the limitation** for compliance purposes

### 6.4 No Automated Testing

**Current:** No test framework, no test files detected anywhere in the codebase.

**What's needed:** Agent system needs automated tests, especially for CC redaction verification, response parsing, and state transitions.

**Recommendation:** Introduce `pytest` for new agent code only. Do not attempt to retrofit tests to the existing 20K-line codebase — the ROI is not there. Focus test coverage on:
- CC redaction (critical for PCI)
- JSON response parsing
- Agent review status state machine
- Cost calculations

---

## 7. Database Changes

### 7.1 New Collection: `agentReviews`

```json
{
  "_id": "ObjectId",
  "record_id": "ObjectId (ref to batchData._id)",
  "batch_id": "string",
  "agent_tier": "field_verification | contextual_review",
  "model": "claude-haiku-4-5-20251001",
  "mode": "shadow | production",
  "decision": "PASS | FLAG | APPROVE | FLAG_FOR_HUMAN_REVIEW | REJECT",
  "confidence": 95,
  "field_results": {
    "amount": { "match": true },
    "donor_name": { "match": true },
    "address": {
      "match": false,
      "image_value": "1247 Bonita Canyon Dr",
      "record_value": "1247 Bonita Canyon Drive"
    },
    "check_number": { "match": true },
    "date": { "match": true },
    "fund": { "match": true }
  },
  "contextual_analysis": {
    "amount_consistent_with_history": true,
    "address_changed": false,
    "fund_consistent": true,
    "potential_duplicate": false
  },
  "reasoning": "Minor address abbreviation difference - likely acceptable.",
  "human_override": null,
  "human_override_by": null,
  "human_override_at": null,
  "tokens_input": 2583,
  "tokens_output": 187,
  "cost_estimate_usd": 0.00313,
  "processing_time_ms": 2340,
  "api_request_id": "msg_01XYZ...",
  "created_at": "ISODate"
}
```

### 7.2 New Collection: `agentConfig`

Runtime configuration for agent behavior. Allows changing thresholds, models, and enabled/disabled state without editing TOML files and restarting the application.

```json
{
  "_id": "ObjectId",
  "key": "agent_flag_threshold",
  "value": 85,
  "updated_by": "ERIC",
  "updated_at": "ISODate"
}
```

### 7.3 Modifications to `batchData` Collection

**New fields on existing donation records:**
- `agent_review_status` — enum: `"pending"` | `"agent_approved"` | `"agent_flagged"` | `"human_reviewed"` (default: not present on legacy records; new records initialize to `"pending"`)
- `agent_review_id` — ObjectId reference to the `agentReviews` document

**New indexes:**
- `{"agent_review_status": 1}` — for efficient polling of pending/flagged records
- `{"constid": 1, "scanDate": -1}` — for donor history queries (if not already indexed)

**Legacy record handling:** Existing records will not have `agent_review_status`. They can be identified by absence of the field and should be excluded from agent processing. No backfill needed.

---

## 8. Integration Points

### Where Agent Review Hooks Into the Pipeline

```
EXISTING PIPELINE (unchanged):
  Scanner
    → .bmp files land in scans/ directory
    → BMP→PNG conversion (cv2.threshold)
    → Base64 encoding
    → Claude 3.7 Sonnet OCR (Anthropic API)
    → Parse key::VALUE response
    → Donor matching (fuzzy search against master CSV)
    → Assemble DataFrame (86 fields)
    → Fernet encrypt 21 sensitive fields
    → Insert into MongoDB batchData collection
                                               |
                                               |  ← agent_review_status = "pending"
                                               |     set on new records at insertion
                                               v
NEW AGENT LAYER (runs separately, triggered from CLI menu):

  1. Poll MongoDB for records where agent_review_status == "pending"

  2. For each record:
     a. Decrypt fields via decrypt_for_agent() — excludes CC data
     b. Load scan images from scans/archive/{batch_id}/{formFront|checkFront}
     c. Redact CC regions from images (image_redaction.py)
     d. Optionally downscale images for token savings
     e. Construct Agent 1 API request: system prompt + redacted image + sanitized record JSON
     f. Call Haiku 4.5 (synchronous)
     g. Parse structured JSON response
     h. Write result to agentReviews collection
     i. Update agent_review_status: "pending" → "agent_approved" or "agent_flagged"

  3. For flagged records (agent_review_status == "agent_flagged"):
     a. Fetch donor history from batchData (last 5-10 gifts by constid)
     b. Construct Agent 2 API request: system prompt + image + record + history + Agent 1 results
     c. Call Sonnet 4.5 (synchronous or batch)
     d. Parse response, write to agentReviews
     e. Update status: "agent_flagged" → "agent_approved" or remains "agent_flagged"
                                               |
                                               v
MODIFIED HUMAN REVIEW (existing CLI, modified to show agent results):

  Reviewer opens "Review Agent-Flagged Records" menu option
    → Sees only records where agent_review_status == "agent_flagged"
    → Agent reasoning displayed alongside record data in Rich panel
    → Reviewer approves, corrects, or overrides
    → Override recorded in agentReviews collection
    → Status updated to "human_reviewed"
```

### Key Constraint: Image Access

The agent service **must run on a machine with access to `W:\OCA Processing\scans\archive\`** since images are stored on the local/network filesystem, not in cloud storage. This means the agent service runs on the same Windows workstation or a machine with the mapped W: drive.

Long-term consideration: migrating images to cloud storage (S3 or Azure Blob Storage) would decouple the agent service from local filesystem access. Not required for MVP.

---

## 9. Security & PCI Considerations

### 9.1 Credit Card Image Redaction — CRITICAL

**Must be implemented before any agent API calls are made.**

**Current state:** Full card images are already being sent to the Anthropic API for OCR. The B-side prompts (`oca_b_side_donation_prompt`, `capital_campaign_b_side_donation_prompt` in `donation_prompts.toml` lines 125-163) explicitly request `credit_card_number::VALUE` and `exp_date::VALUE`. This is an existing PCI concern, not one introduced by the agent system.

**Agent system requirement:** Since the agents compare extracted fields against images to verify accuracy, they do NOT need credit card data. The entire CC region on B-side form images should be blacked out before sending to the API.

**Implementation approach:**
- Use the existing `create_bounding_boxes()` pattern in `new_process_scans.py` (line 4729) to define CC masking regions per form type
- Apply PIL `ImageDraw.rectangle()` with solid black fill over the CC region
- Form layouts are standardized — fixed-coordinate masking is viable
- Need separate mask coordinates for each form type (OCA, capital campaign, payment, misc)
- Test thoroughly: visually verify CC data is fully obscured on each form type

### 9.2 Record Data Sanitization

- Decrypt all encrypted fields **EXCEPT** `cc_num`, `cvv`, `cc_exp` when constructing agent API payloads
- If partial CC verification is desired in the future: decrypt and truncate to first 6 + last 4 digits only (e.g., `4916-67XX-XXXX-5015`) — truncated PANs are generally not considered cardholder data under PCI-DSS
- **Never** include full PAN, CVV, or expiration date in any API request to the agent
- The `cc_name` and `cc_type` fields are lower risk but should also be excluded unless specifically needed

### 9.3 API Key Security

- Currently all API keys are in plaintext in `OCA.toml` (lines 37-46): Anthropic, OpenAI, Azure, Whisper, email password
- At minimum: move the Anthropic API key to an environment variable for the agent service
- Consider a separate API key for the agent service (distinct from the OCR key) for independent usage tracking and rate limiting
- Long-term: migrate all API keys to Windows Credential Manager or environment variables

### 9.4 Agent Write Permissions

- Agent service should only write to the `agentReviews` collection
- Agent should **NEVER** directly modify donation data in `batchData` (except updating `agent_review_status` and `agent_review_id`)
- All data corrections proposed by agents must go through human approval
- Implement this at the MongoDB user level if possible (dedicated service account with limited write permissions)

### 9.5 Audit Trail

- Every agent decision must be logged with: record_id, decision, confidence, model, tokens, cost, timestamp
- Every human override must be logged with: reviewer name, original agent decision, override decision, timestamp
- The `agentReviews` collection serves as the primary audit trail
- Consider additional file-based logging for redundancy

---

## 10. Critical Decisions Before Development

These decisions must be resolved before implementation work begins:

### 1. Processing Trigger Model
Should agent review run:
- **(a) Automatically** after OCR completes within the scan pipeline?
- **(b) As a CLI menu option** the operator manually triggers?
- **(c) As a scheduled Windows task** running on a timer?

**Recommendation:** (b) initially — provides manual control during shadow mode rollout. Can migrate to (a) or (c) after validation.

### 2. Shadow Mode Strategy
During Phase 1, agents run in parallel with human reviewers but do NOT affect the workflow. Questions:
- Store shadow results in the same `agentReviews` collection? **Yes** — with a `mode: "shadow"` flag.
- How long to run shadow mode? **2-4 weeks minimum** to collect statistically significant comparison data.
- What agreement rate threshold triggers production cutover? Recommend **95%+ agreement** with human reviewers.

### 3. Image Access Architecture
Images are on local/network filesystem (`W:\OCA Processing\scans\archive\`). The agent service must have filesystem access.
- Is this acceptable long-term?
- Should images migrate to cloud storage (S3/Azure Blob)?
- **Recommendation:** Acceptable for MVP. Plan for cloud migration as a future enhancement.

### 4. Official SDK vs Raw Requests
The existing OCR uses `requests.post()` directly. The agent service should use the official `anthropic` Python SDK.
- Both can coexist — no refactor of existing OCR code needed.
- The SDK provides prompt caching, batch API, streaming, and better error handling out of the box.

### 5. Legacy Record Handling
Existing records in `batchData` do not have `agent_review_status`.
- Should the agent process historical records for validation/benchmarking? **Recommend no** — only process new records going forward. Legacy records identified by absence of the field.
- Exception: could run a one-time shadow pass on a historical batch to generate initial benchmark data.

### 6. Confidence Threshold
What confidence score triggers a flag?
- Start at **85** — records with agent confidence below 85 get flagged.
- This will be tuned during shadow mode based on actual agreement rates.
- The threshold should be configurable at runtime (via `agentConfig` collection or TOML).

### 7. Form-Type-Specific Prompts
Different form types (OCA donation, capital campaign, payment, misc, checks) have different field layouts and expected fields.
- Agent 1 needs different prompts per form type — matching the existing pattern in `donation_prompts.toml` (10+ form-specific prompts).
- Form type is determinable from batch type naming convention (`_CHKS_`, `_CC_`, `_MISC_`, `_PP`, `_PL`, `_SS_`) or the `gftype`/`attrdesc` fields.

---

## 11. Recommended Build Order

### Phase 0: Foundation (1-2 weeks)
1. Add `agent_review_status` and `agent_review_id` to `output_columns` and record template in `new_process_scans.py`
2. Create `agentReviews` collection with schema and indexes in MongoDB
3. Add agent configuration keys to `OCA.toml`
4. Set up `pytest` infrastructure for new code
5. Move Anthropic API key to environment variable

### Phase 1: Image Redaction (1 week)
6. Build `image_redaction.py` — CC region masking per form type
7. Build image downscaling (1500x2000 to 1000x1300)
8. Test redaction thoroughly — visually verify CC data is fully obscured on every form type
9. **GATE: PCI review of redaction approach before proceeding to API calls**

### Phase 2: Agent 1 — Field Verification (2-3 weeks)
10. Build `agent_review_service.py` — Agent 1 core logic (Haiku 4.5)
11. Design and iterate on Agent 1 system prompt(s) in `agent_prompts.toml`
12. Build JSON response parser with validation and error handling
13. Integrate with `MongoDBDataUtil` — new methods for reading records and writing reviews
14. Add `decrypt_for_agent()` to `encryption_utils.py`
15. Build CLI trigger in `oca_batch_processing.py` (new menu option)
16. Test with real scan data in shadow mode — compare against human reviewer decisions

### Phase 3: Agent 2 — Contextual Review (1-2 weeks)
17. Build `donor_history_utils.py` — donor history aggregation from `batchData`
18. Extend `agent_review_service.py` with Agent 2 logic (Sonnet 4.5)
19. Design Agent 2 system prompt with anomaly detection patterns
20. Test with flagged records from Agent 1 output

### Phase 4: Human Review Integration (1-2 weeks)
21. Modify `display_edit_information()` to show agent results Rich panel alongside record data
22. Modify review queue to filter by `agent_review_status` (show only flagged records)
23. Add human override tracking — record when reviewer disagrees with agent decision
24. Build CLI-based metrics report (pass rate, flag rate, human override rate, cost tracking)

### Phase 5: Shadow Mode Validation (2-4 weeks of running)
25. Run agents on all new records in parallel with existing human reviewers
26. Compare agent decisions to human reviewer decisions
27. Tune prompts and confidence thresholds based on disagreement patterns
28. Measure: agreement rate, false positive rate (agent flagged but human approved), false negative rate (agent approved but human would have flagged)

### Phase 6: Production Cutover (after shadow validation)
29. Switch agent from shadow to production routing
30. Only flagged records go to human review queue
31. Reduce to one human reviewer
32. Monitor human override rate continuously — if it rises, investigate prompt or threshold issues
33. Enable Batch API for Agent 2 if cost optimization warranted

---

## 12. Files Summary

| File | Action | Purpose |
|------|--------|---------|
| `agent_review_service.py` | **CREATE** | Core agent orchestration (~500-800 lines) |
| `image_redaction.py` | **CREATE** | CC redaction + image preprocessing (~150-250 lines) |
| `donor_history_utils.py` | **CREATE** | Donor history aggregation for Agent 2 (~200-300 lines) |
| `config_data/agent_prompts.toml` | **CREATE** | Agent system prompts and JSON output schemas |
| `test_agent_review.py` | **CREATE** | Automated tests for agent components (~200-300 lines) |
| `new_process_scans.py` | **MODIFY** | Add 2 fields to `output_columns` (line 67) + record template (line 750) |
| `mongo_utils.py` | **MODIFY** | Add ~7 new methods for agent review CRUD + donor history |
| `oca_batch_processing.py` | **MODIFY** | New menu options + agent results display in review UI |
| `encryption_utils.py` | **MODIFY** | Add `decrypt_for_agent()` method with CC exclusion |
| `config_data/OCA.toml` | **MODIFY** | Add agent configuration section (~12 new keys) |

**Total estimated new code:** ~1,050-1,650 lines across 5 new files
**Total estimated modifications:** ~300-500 lines across 5 existing files

---

## 13. Verification & Testing Plan

### End-to-End Test Sequence

1. Process a test batch through the existing OCR pipeline. Verify records land in MongoDB with `agent_review_status: "pending"`.
2. Run agent service from the new CLI menu option. Verify Agent 1 processes all pending records.
3. Inspect `agentReviews` documents — verify correct field-by-field comparison results.
4. Verify flagged records (confidence < threshold) are routed to Agent 2.
5. Verify Agent 2 processes flagged records with donor history context.
6. Open human review interface. Verify agent results are displayed alongside record data in the Rich panel.
7. Override an agent decision. Verify override is recorded in `agentReviews` with reviewer name and timestamp.
8. Run the metrics report. Verify pass/flag/override rates are calculated correctly.

### Security Verification

9. **CC redaction:** Visually inspect redacted images for every form type. Verify no card numbers are visible.
10. **API payload audit:** Log and inspect actual API request payloads. Verify no `cc_num`, `cvv`, or `cc_exp` values appear in any request.
11. **Decryption audit:** Verify `decrypt_for_agent()` excludes CC fields while correctly decrypting other PII fields.

### Accuracy Benchmarking (Shadow Mode)

12. Run agents on a representative batch of records that have already been human-reviewed.
13. Compare agent decisions to actual human decisions.
14. Calculate: agreement rate, false positive rate, false negative rate.
15. Target: 95%+ agreement rate before production cutover.
16. Test with each form type: OCA donation, capital campaign, payment form, check, misc form, CC form.

### Cost Verification

17. After processing a batch, compare actual API costs (from Anthropic dashboard) against cost estimates in `agentReviews` documents.
18. Verify prompt caching is working (check `cache_read_input_tokens` in API response).
19. If image downscaling is enabled, verify legibility is maintained by comparing agent accuracy on full-size vs downscaled images.
