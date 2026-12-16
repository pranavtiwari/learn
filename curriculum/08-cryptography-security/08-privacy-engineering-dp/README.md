# Lesson 08-08: Privacy Engineering: PII Redaction & Differential Privacy (ε-DP)

**Track:** `08-cryptography-security` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min

> Prerequisite: Lesson 08-01 (hashing/HMAC/KDFs) — this lesson is about *what may leave the building*, not how keys are wrapped.

---

## 1. Why This Matters

Logs, analytics tables, and support tickets routinely carry emails, SSNs, card numbers, and phone numbers. Shipping them downstream "for debugging" creates breach liability, and simply deleting obvious identifiers does not anonymize a dataset: quasi-identifiers (ZIP + age + admission date) re-identify people in combination, and exact aggregate answers leak individual records one query at a time (differencing attacks).

This lesson builds the three standard defenses as one pipeline in `privacy.py`:

- **Detect + redact/tokenize structured PII** so raw values never reach logs — with a Luhn gate so ordinary numbers are not mangled.
- **Check k-anonymity / l-diversity** on released tables so no quasi-identifier group is smaller than `k`, and no group reveals a single sensitive value.
- **Answer aggregates with ε-differential privacy**: calibrated Laplace noise plus a hard privacy-budget accountant, so each additional query measurably costs budget.

---

## 2. Core Mental Model

```text
raw text / records
      │
      ▼
┌─────────────┐   ┌────────────┐   ┌──────────────┐   ┌────────────────────┐
│ 1. DETECT   │──▶│ 2. REDACT  │──▶│ 3. AGGREGATE │──▶│ 4. DP QUERY ENGINE │
│ find_pii()  │   │ replace /  │   │ k-anonymity  │   │ Laplace noise      │
│ email/ssn/  │   │ tokenize   │   │ l-diversity  │   │ ε-budget accountant│
│ card(Luhn)/ │   │ [REDACTED] │   │ suppress_to_k│   │ count/sum/mean/    │
│ phone       │   │ [email_1]  │   │              │   │ histogram          │
└─────────────┘   └────────────┘   └──────────────┘   └────────────────────┘
      ▲ overlap: earliest start wins, longest wins ties        │
      └────────────── budget exhausted → BudgetExhaustedError ──┘
```

### PII detection & redaction

- Patterns (priority via candidate collection, then greedy non-overlap by `(start, -length)`): email, SSN `\d{3}-\d{2}-\d{4}`, credit card 13–19 digits (spaces/dashes allowed), phone (`+1-555-123-4567`, `555-123-4567`, `(555) 123-4567`, `5551234567`, bounded by `(?<![\d-])` and `(?![\d-])` so dashed card/order IDs are not partially matched).
- **Credit cards must pass Luhn** (`luhn_valid` strips spaces/dashes, requires 13–19 digits). A 16-digit string that fails Luhn is *not* redacted — this avoids destroying order IDs that merely look card-shaped.
- `mode="replace"` → `[REDACTED]` (or a custom replacement). `mode="tokenize"` → `[email_1]`, `[phone_2]`… counters are **per kind, per `Redactor` instance**, assigned in first-appearance order; the same `(kind, value)` always maps to the same token on that instance. Tokenization preserves joinability/linkability — that is exactly its risk: consistent pseudonyms let an attacker correlate records across datasets, so tokenized output is still personal data.
- `redact_obj` deep-copies dicts/lists/tuples/sets (string keys redacted too, non-string keys and all other values unchanged) in tokenize mode sharing one `Redactor`'s state; the input is never mutated. Spans are applied right-to-left so earlier offsets stay valid.

### k-anonymity & l-diversity — and their limits

Group records by the quasi-identifiers. **k-anonymous**: every group has ≥ `k` records (`check_k_anonymity` reports the minimum group size and the sorted violating groups; empty input is vacuously `(True, 0, ())`). `suppress_to_k` drops records in violating groups. **l-diverse**: every group has ≥ `l` distinct sensitive values (`check_l_diversity`).

Limits to state out loud: these are properties of *this* table against *these* quasi-identifiers. They do not compose safely across releases, are brittle against auxiliary data (background knowledge attacks), generalize poorly to high-dimensional data, and l-diversity still allows skewed distributions to leak. They are a useful release check, not a proof of anonymity — which is why the pipeline ends in DP.

### ε-differential privacy, bounded DP sensitivity, composition

A randomized mechanism `M` is **ε-DP** if, for any two neighboring datasets `D, D′` differing in **one person's record** and any output set `S`:
`Pr[M(D) ∈ S] ≤ e^ε · Pr[M(D′) ∈ S]`. Smaller ε = stronger privacy, more noise.

- **Bounded (replace-one) DP & Laplace mechanism:** Here `D` and `D′` have a **fixed public size `n`** and differ by replacing one record. For a numeric query with **L1 sensitivity** `Δ` = max change from replacing one record, add `Laplace(0, Δ/ε)` noise:
  - `sum_query` and `mean_query` **clamp** every record value to `[lower, upper]` (`min(max(v, lower), upper)`) before summing, guaranteeing `Δ = upper − lower` (sum) and `Δ = (upper − lower) / n` (mean) even when raw data contains outliers.
  - `histogram` has **bounded L1 sensitivity `Δ = 2`** (replacing one record can decrement its old bin by 1 and increment its new bin by 1), so each bin receives `Laplace(0, 2.0 / ε)` noise.
  - `count` adds `Laplace(0, 1.0 / ε)` (valid under both bounded DP where `n` is public and unbounded add/remove DP where `Δ = 1`).
- **Sequential composition**: queries against the *same* records add their ε costs — total spend must stay ≤ budget (`PrivacyAccountant.spend`; overspend raises `BudgetExhaustedError` and records nothing).
- **Parallel composition**: queries over **disjoint** subsets (histogram bins — each record lands in at most one bin) cost only `max(εᵢ)`, so `histogram` spends its ε **once**, not per bin.
- **Implementation & numerical caveats:** Seeded `random.Random` makes the engine reproducible in tests; production DP must use a CSPRNG. Furthermore, naive IEEE-754 `float64` inverse-CDF Laplace sampling can leak low-order mantissa bits (Mironov, 2012, *On Significance of the Least Significant Bits For Differential Privacy*); production libraries (e.g., OpenDP / Google DP) use snapping mechanisms or discrete Laplace / exact arithmetic. All numeric inputs (`epsilon_total`, `epsilon`, `scale`, `lower`, `upper`, `edges`, and record values) must be finite (`math.isfinite`) to block `NaN`/`inf` validation bypasses.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 08-08
```

Open `work/08-08/privacy.py` and implement (stdlib only):

1. `luhn_valid(digits)` — strip spaces/dashes; require 13–19 digits, all numeric; standard Luhn checksum (double every second digit from the right).
2. `find_pii(text) -> list[PIIFinding]` — `@dataclass(frozen=True) PIIFinding(kind, start, end, value)` with kinds `"email"`, `"ssn"`, `"credit_card"`, `"phone"`. Collect candidates from all patterns, sort by `(start, -(length))`, greedily accept non-overlapping; credit-card candidates additionally need `luhn_valid` on their normalized digits. Return sorted by start; spans slice back to `value`.
3. `class Redactor(replacement="[REDACTED]")` with `redact_text(text, mode="replace")` (`"tokenize"` → `[{kind}_{n}]`, per-kind counters persisting per instance, same value → same token; invalid mode → `ValueError`; apply spans right-to-left) and `redact_obj(obj)` (deep copy in tokenize mode; dict string keys too; list/tuple/set preserved; input unmutated). Module-level `redact_text(text, mode="replace")` uses a fresh `Redactor` per call.
4. `check_k_anonymity(records, quasi_identifiers, k) -> KResult(is_k_anonymous, min_group_size, violating_groups)` (group key = `tuple(rec.get(q) …)`, missing → `None`; violating groups sorted; empty → `(True, 0, ())`; `k < 1` → `ValueError`), `suppress_to_k(...)` (group size ≥ k; order and dict identity preserved), `check_l_diversity(records, quasi_identifiers, sensitive, l)` (sorted groups with < l distinct sensitive values; `l < 1` → `ValueError`).
5. `class PrivacyAccountant(epsilon_total)` — finite `> 0` else `ValueError`; read-only `spent` / `remaining` properties; `spend(epsilon)` validates finite `> 0` and raises `BudgetExhaustedError` **without recording** if `spent >= total` or `spent + epsilon > total` (allowing only relative float-rounding `math.isclose(..., rel_tol=1e-12, abs_tol=0.0)` and clamping `_spent <= total`).
6. `laplace_sample(scale, rng)` — inverse CDF: `u = rng.random() − 0.5`; `−scale·sign(u)·ln(1 − 2|u|)`; finite `scale > 0` else `ValueError`.
7. `class DPQueryEngine(records, epsilon_total, seed=0)` — exposes `.accountant` and `.rng`; `count(epsilon)` (`1/ε` scale), `sum_query(column, lower, upper, epsilon)` (clamps each value to `[lower, upper]`), `mean_query(...)` (clamps each value to `[lower, upper]`, empty records → `ValueError`), `histogram(column, edges, epsilon)` (bins `[edges[i], edges[i+1])`, last bin inclusive; finite strictly increasing edges, len ≥ 2; scale `2.0 / ε` for bounded L1 sensitivity 2; spends ε **once**). Finite `upper > lower` else `ValueError`; missing columns (`KeyError`) and validation errors fail before any budget is spent or noise drawn.

Run the automated test suite:

```bash
./learn test 08-08
./learn test 08-08 --solution   # reference implementation
./learn hint 08-08 --level 1    # progressive hints
```

---

## 4. Further Reading

- Dwork, McSherry, Nissim & Smith (2006), *Calibrating Noise to Sensitivity in Private Data Analysis* — the Laplace mechanism and ε-DP definition from §2.
- NISTIR 8053 / NIST de-identification guidance (*De-Identification of Personal Information*, and the NIST Privacy Framework resources) — practical k-anonymity/l-diversity release checks and their stated limits.
- Sweeney (2002), *k-Anonymity: A Model for Protecting Privacy* — the original quasi-identifier attack model (and the re-identification of Governor Weld's records).
- Dwork & Roth (2014), *The Algorithmic Foundations of Differential Privacy* — composition theorems (sequential vs. parallel) behind the accountant.
