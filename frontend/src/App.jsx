import { createElement, useMemo, useState } from "react"
import {
  AlertTriangle,
  ArrowRightLeft,
  CheckCircle2,
  Copy,
  FileCode2,
  Loader2,
  Play,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  TestTube2,
  ThumbsDown,
  ThumbsUp,
  Wrench,
} from "lucide-react"

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000"
// Optional. Anything in a Vite env var ships in the browser bundle, so this is
// only suitable for private deployments (see backend/src/security.py).
const API_KEY = import.meta.env.VITE_API_KEY || ""

const FEEDBACK_REASONS = [
  ["irrelevant_precedent", "Similar cases are not relevant"],
  ["wrong_severity", "Severity is wrong"],
  ["false_positive", "Not a real vulnerability"],
  ["other", "Something else"],
]

const SAMPLE_CONTRACT = `// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract Vault {
    mapping(address => uint256) public balances;

    function deposit() external payable {
        balances[msg.sender] += msg.value;
    }

    function withdraw() external {
        uint256 amount = balances[msg.sender];
        require(amount > 0, "no balance");

        (bool ok,) = msg.sender.call{value: amount}("");
        require(ok, "transfer failed");

        balances[msg.sender] = 0;
    }
}`

const severityStyles = {
  Critical: "bg-red-50 text-red-700 border-red-200",
  High: "bg-orange-50 text-orange-700 border-orange-200",
  Medium: "bg-amber-50 text-amber-800 border-amber-200",
  Low: "bg-sky-50 text-sky-700 border-sky-200",
  Info: "bg-zinc-50 text-zinc-600 border-zinc-200",
}

function App() {
  const [mode, setMode] = useState("audit")
  const [code, setCode] = useState(SAMPLE_CONTRACT)
  const [code2, setCode2] = useState("")
  const [audit, setAudit] = useState(null)
  const [comparison, setComparison] = useState(null)
  const [pocs, setPocs] = useState([])
  const [fixResult, setFixResult] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [loading, setLoading] = useState("")
  const [error, setError] = useState("")

  const findings = useMemo(() => audit?.report?.findings || [], [audit])
  const selectedFinding = useMemo(() => {
    return findings.find((finding) => finding.id === selectedId) || findings[0]
  }, [findings, selectedId])
  const selectedRag = useMemo(() => {
    return audit?.rag_analysis?.find(
      (item) => item.finding_id === selectedFinding?.id,
    )
  }, [audit, selectedFinding])
  const selectedPoc = useMemo(() => {
    return pocs.find((poc) => poc.finding_id === selectedFinding?.id)
  }, [pocs, selectedFinding])

  async function postJson(path, payload) {
    const headers = { "Content-Type": "application/json" }
    if (API_KEY) headers["X-API-Key"] = API_KEY
    const response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    })

    if (!response.ok) {
      let detail = ""
      try {
        const body = await response.json()
        detail = body.error || (typeof body.detail === "string" ? body.detail : "")
      } catch {
        detail = ""
      }
      if (response.status === 429) {
        const wait = response.headers.get("Retry-After")
        throw new Error(`Rate limit reached. Try again in ${wait || "a few"} seconds.`)
      }
      if (response.status === 401) throw new Error("The API key is missing or invalid.")
      if (response.status === 422) throw new Error(detail || "The contract was rejected (empty or too large).")
      throw new Error(detail || `Request failed with ${response.status}`)
    }

    return response.json()
  }

  async function sendFeedback(findingId, rating, reason = "other", comment = "") {
    const traceId = audit?.trace_id
    if (!traceId) throw new Error("This audit has no trace id, so feedback cannot be linked.")
    await postJson("/feedback", { trace_id: traceId, finding_id: findingId, rating, reason, comment })
  }

  async function runAudit() {
    setError("")
    setLoading("audit")
    setPocs([])
    setFixResult(null)
    try {
      const result = await postJson("/audit", { code })
      setAudit(result)
      setSelectedId(result?.report?.findings?.[0]?.id || null)
    } catch (err) {
      setError(err.message || "Unable to run audit")
    } finally {
      setLoading("")
    }
  }

  async function runPoc() {
    setError("")
    setLoading("poc")
    try {
      const result = await postJson("/poc", {
        code,
        report: audit?.report,
        rag_analysis: audit?.rag_analysis,
      })
      setPocs(result.pocs || [])
    } catch (err) {
      setError(err.message || "Unable to generate PoCs")
    } finally {
      setLoading("")
    }
  }

  async function runFix() {
    setError("")
    setLoading("fix")
    try {
      const result = await postJson("/fix-code", {
        code,
        report: audit?.report,
        rag_analysis: audit?.rag_analysis,
      })
      setFixResult(result)
    } catch (err) {
      setError(err.message || "Unable to generate fixed code")
    } finally {
      setLoading("")
    }
  }

  async function runCompare() {
    setError("")
    setLoading("compare")
    try {
      const result = await postJson("/version", { code1: code, code2 })
      setComparison(result)
    } catch (err) {
      setError(err.message || "Unable to compare versions")
    } finally {
      setLoading("")
    }
  }

  return (
    <main className="min-h-screen bg-[#f7f7f4] text-zinc-950">
      <div className="mx-auto flex min-h-screen max-w-[1680px] flex-col px-5 py-6 sm:px-8 lg:px-10 lg:py-8">
        <Header mode={mode} setMode={setMode} />

        {error && (
          <div className="mt-6 flex items-center gap-3 rounded border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <AlertTriangle size={16} />
            <span>{error}</span>
          </div>
        )}

        {mode === "audit" ? (
          <section className="mt-6 grid flex-1 gap-6 2xl:grid-cols-[minmax(520px,0.82fr)_minmax(780px,1.18fr)]">
            <EditorPanel
              code={code}
              setCode={setCode}
              loading={loading}
              onAudit={runAudit}
              onPoc={runPoc}
              onFix={runFix}
              hasAudit={Boolean(audit)}
            />
            <AuditPanel
              audit={audit}
              findings={findings}
              selectedFinding={selectedFinding}
              selectedRag={selectedRag}
              selectedPoc={selectedPoc}
              fixResult={fixResult}
              onUseFixedCode={setCode}
              pocs={pocs}
              selectedId={selectedId}
              setSelectedId={setSelectedId}
              loading={loading}
              onFeedback={sendFeedback}
            />
          </section>
        ) : (
          <ComparePanel
            code={code}
            setCode={setCode}
            code2={code2}
            setCode2={setCode2}
            loading={loading}
            onCompare={runCompare}
            comparison={comparison}
          />
        )}
      </div>
    </main>
  )
}

function Header({ mode, setMode }) {
  return (
    <header className="flex flex-col gap-5 border-b border-zinc-200 pb-6 lg:flex-row lg:items-center lg:justify-between">
      <div>
        <div className="flex items-center gap-4">
          <div className="flex h-12 w-12 items-center justify-center rounded bg-zinc-950 text-white shadow-sm">
            <ShieldCheck size={23} />
          </div>
          <div>
            <h1 className="text-3xl font-semibold tracking-normal">
              VeriAudit AI
            </h1>
            <p className="mt-1 text-sm text-zinc-600">
              Security review workspace.
            </p>
          </div>
        </div>
      </div>
      <div className="flex w-full rounded border border-zinc-200 bg-white p-1.5 shadow-sm sm:w-auto">
        <button
          className={`segmented-button ${mode === "audit" ? "active" : ""}`}
          onClick={() => setMode("audit")}
        >
          <SearchCheck size={16} />
          Audit
        </button>
        <button
          className={`segmented-button ${mode === "compare" ? "active" : ""}`}
          onClick={() => setMode("compare")}
        >
          <ArrowRightLeft size={16} />
          Compare
        </button>
      </div>
    </header>
  )
}

function EditorPanel({
  code,
  setCode,
  loading,
  onAudit,
  onPoc,
  onFix,
  hasAudit,
}) {
  return (
    <section className="flex min-h-[760px] flex-col overflow-hidden rounded border border-zinc-200 bg-white shadow-panel">
      <div className="flex flex-col gap-4 border-b border-zinc-200 px-5 py-5 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex items-center gap-2 text-sm font-medium text-zinc-800">
          <FileCode2 size={17} />
          Solidity Source
        </div>
        <div className="flex flex-wrap gap-3">
          <IconButton
            onClick={onAudit}
            disabled={loading !== ""}
            icon={loading === "audit" ? Loader2 : Play}
            label={loading === "audit" ? "Auditing" : "Run Audit"}
            spinning={loading === "audit"}
          />
          <IconButton
            onClick={onPoc}
            disabled={!hasAudit || loading !== ""}
            icon={loading === "poc" ? Loader2 : TestTube2}
            label={loading === "poc" ? "Generating" : "Generate PoC"}
            spinning={loading === "poc"}
            secondary
          />
          <IconButton
            onClick={onFix}
            disabled={!hasAudit || loading !== ""}
            icon={loading === "fix" ? Loader2 : Wrench}
            label={loading === "fix" ? "Fixing" : "Fix Code"}
            spinning={loading === "fix"}
            secondary
          />
        </div>
      </div>
      <textarea
        value={code}
        onChange={(event) => setCode(event.target.value)}
        spellCheck="false"
        className="min-h-[680px] flex-1 resize-none bg-[#141414] p-5 font-mono text-[13px] leading-6 text-zinc-100 outline-none"
      />
    </section>
  )
}

function AuditPanel({
  audit,
  findings,
  selectedFinding,
  selectedRag,
  selectedPoc,
  fixResult,
  onUseFixedCode,
  pocs,
  selectedId,
  setSelectedId,
  loading,
  onFeedback,
}) {
  if (!audit) {
    return (
      <section className="flex min-h-[760px] items-center justify-center rounded border border-dashed border-zinc-300 bg-white px-10 text-center shadow-panel">
        <div className="max-w-lg">
          <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded bg-emerald-50 text-emerald-700">
            <Sparkles size={24} />
          </div>
          <h2 className="text-xl font-semibold">Ready for review</h2>
          <p className="mt-3 text-sm leading-7 text-zinc-600">
            Paste a Solidity contract and run an audit. The PoC step will reuse
            the completed report and RAG analysis from this screen.
          </p>
        </div>
      </section>
    )
  }

  const summary = audit.report?.audit_summary || {}

  return (
    <section className="grid min-h-[760px] gap-6 xl:grid-cols-[340px_minmax(0,1fr)]">
      <aside className="rounded border border-zinc-200 bg-white shadow-panel">
        <div className="border-b border-zinc-200 px-5 py-5">
          <p className="text-base font-semibold">{audit.report?.contract_name}</p>
          <p className="mt-2 text-sm text-zinc-500">
            {summary.overall_risk || "Unknown"} overall risk
          </p>
        </div>
        <div className="grid grid-cols-2 gap-3 p-4">
          <Stat label="Total" value={summary.total_findings ?? findings.length} />
          <Stat label="High" value={summary.high ?? 0} tone="orange" />
          <Stat label="Medium" value={summary.medium ?? 0} tone="amber" />
          <Stat label="Low" value={summary.low ?? 0} tone="sky" />
        </div>
        <div className="border-t border-zinc-200 p-3">
          {findings.length === 0 ? (
            <p className="px-2 py-3 text-sm text-zinc-500">
              No findings returned.
            </p>
          ) : (
            findings.map((finding) => (
              <button
                key={finding.id}
                onClick={() => setSelectedId(finding.id)}
                className={`finding-row ${
                  selectedId === finding.id ? "selected" : ""
                }`}
              >
                <span className="truncate text-sm font-medium">
                  {finding.title}
                </span>
                <SeverityBadge severity={finding.severity} />
              </button>
            ))
          )}
        </div>
      </aside>

      <section className="overflow-hidden rounded border border-zinc-200 bg-white shadow-panel">
        <div className="border-b border-zinc-200 px-6 py-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-medium uppercase tracking-[0.12em] text-zinc-500">
                Finding Detail
              </p>
              <h2 className="mt-2 text-2xl font-semibold">
                {selectedFinding?.title || "No selected finding"}
              </h2>
            </div>
            {selectedFinding && (
              <div className="flex flex-col items-end gap-3">
                <SeverityBadge severity={selectedFinding.severity} large />
                <FeedbackBar
                  key={`${audit.trace_id}-${selectedFinding.id}`}
                  findingId={selectedFinding.id}
                  onFeedback={onFeedback}
                />
              </div>
            )}
          </div>
          {audit.report?.guardrail?.injection_detected && (
            <div className="mt-4 flex items-start gap-3 rounded border border-orange-200 bg-orange-50 px-4 py-3 text-sm text-orange-800">
              <AlertTriangle size={16} className="mt-0.5 shrink-0" />
              <span>
                This contract contains text that tries to instruct an AI auditor
                (lines {[...new Set(audit.report.guardrail.indicators.map((i) => i.line))].join(", ")}).
                Treat it as hostile and review it manually.
              </span>
            </div>
          )}
        </div>

        <div className="max-h-[700px] overflow-auto p-6">
          {selectedFinding ? (
            <div className="space-y-6">
              <DetailBlock title="Description">
                {selectedFinding.description}
              </DetailBlock>
              <DetailBlock title="Exploit Scenario">
                {selectedFinding.exploit_scenario}
              </DetailBlock>
              <DetailBlock title="Recommendation">
                {selectedRag?.refined_recommendation ||
                  selectedFinding.recommendation}
              </DetailBlock>

              <div className="grid gap-5 lg:grid-cols-2">
                <InfoCard title="Affected Functions">
                  <TokenList values={selectedFinding.affected_functions} />
                </InfoCard>
                <InfoCard title="References">
                  <TokenList values={selectedFinding.references} />
                </InfoCard>
              </div>

              <RagCard item={selectedRag} />
              <PocCard poc={selectedPoc} loading={loading === "poc"} pocs={pocs} />
              <FixedCodeCard
                fixResult={fixResult}
                loading={loading === "fix"}
                onUseFixedCode={onUseFixedCode}
              />
            </div>
          ) : (
            <p className="text-sm text-zinc-500">Select a finding to inspect.</p>
          )}
        </div>
      </section>
    </section>
  )
}

function FeedbackBar({ findingId, onFeedback }) {
  const [state, setState] = useState("idle") // idle | choosing | sending | sent | error
  const [rating, setRating] = useState(null)
  const [reason, setReason] = useState(FEEDBACK_REASONS[0][0])
  const [comment, setComment] = useState("")
  const [message, setMessage] = useState("")

  async function submit(value, why = "other", note = "") {
    setState("sending")
    try {
      await onFeedback(findingId, value, why, note)
      setRating(value)
      setState("sent")
    } catch (err) {
      setMessage(err.message || "Could not send feedback")
      setState("error")
    }
  }

  if (state === "sent") {
    return (
      <p className="text-xs text-zinc-500">
        {rating === "up" ? "Thanks, marked as helpful." : "Thanks. This finding will be reviewed as a test case."}
      </p>
    )
  }

  if (state === "choosing") {
    return (
      <div className="w-72 space-y-2 rounded border border-zinc-200 bg-zinc-50 p-3 text-left">
        <label className="block text-xs font-medium text-zinc-600" htmlFor={`reason-${findingId}`}>
          What was wrong?
        </label>
        <select
          id={`reason-${findingId}`}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className="w-full rounded border border-zinc-300 bg-white px-2 py-1 text-sm"
        >
          {FEEDBACK_REASONS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <textarea
          value={comment}
          onChange={(e) => setComment(e.target.value.slice(0, 1000))}
          placeholder="Optional details"
          rows={2}
          className="w-full rounded border border-zinc-300 bg-white px-2 py-1 text-sm"
        />
        <div className="flex justify-end gap-2">
          <button onClick={() => setState("idle")} className="px-2 py-1 text-xs text-zinc-600">
            Cancel
          </button>
          <button
            onClick={() => submit("down", reason, comment)}
            className="rounded bg-zinc-900 px-3 py-1 text-xs font-medium text-white"
          >
            Send
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex items-center gap-2 text-xs text-zinc-500">
      <span>Was this finding useful?</span>
      <button
        aria-label="Helpful"
        disabled={state === "sending"}
        onClick={() => submit("up")}
        className="rounded border border-zinc-200 p-1.5 hover:bg-emerald-50 hover:text-emerald-700"
      >
        <ThumbsUp size={14} />
      </button>
      <button
        aria-label="Not helpful"
        disabled={state === "sending"}
        onClick={() => setState("choosing")}
        className="rounded border border-zinc-200 p-1.5 hover:bg-red-50 hover:text-red-700"
      >
        <ThumbsDown size={14} />
      </button>
      {state === "error" && <span className="text-red-700">{message}</span>}
    </div>
  )
}

function FixedCodeCard({ fixResult, loading, onUseFixedCode }) {
  async function copyFixedCode() {
    if (!fixResult?.fixed_code) return
    await navigator.clipboard.writeText(fixResult.fixed_code)
  }

  return (
    <InfoCard title="Corrected Code">
      {loading ? (
        <div className="flex items-center gap-2 text-sm text-zinc-600">
          <Loader2 className="animate-spin" size={16} />
          Generating a patched contract from the audit report and RAG analysis.
        </div>
      ) : fixResult?.fixed_code ? (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="secondary-button"
              onClick={copyFixedCode}
            >
              <Copy size={16} />
              Copy
            </button>
            <button
              type="button"
              className="primary-button"
              onClick={() => onUseFixedCode(fixResult.fixed_code)}
            >
              <Wrench size={16} />
              Use Fixed Code
            </button>
          </div>
          {fixResult.changes?.length > 0 && (
            <ul className="space-y-2">
              {fixResult.changes.map((change) => (
                <li key={change} className="text-sm leading-6 text-zinc-700">
                  {change}
                </li>
              ))}
            </ul>
          )}
          <pre className="code-output">{fixResult.fixed_code}</pre>
          {fixResult.warnings?.length > 0 && (
            <div className="rounded border border-amber-200 bg-amber-50 p-3">
              <p className="text-sm font-semibold text-amber-900">Warnings</p>
              <ul className="mt-2 space-y-1">
                {fixResult.warnings.map((warning) => (
                  <li key={warning} className="text-sm leading-6 text-amber-900">
                    {warning}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : (
        <p className="text-sm text-zinc-500">
          Run an audit, then use Fix Code to generate a corrected contract from
          the report and RAG analysis.
        </p>
      )}
    </InfoCard>
  )
}

function ComparePanel({
  code,
  setCode,
  code2,
  setCode2,
  loading,
  onCompare,
  comparison,
}) {
  const verdict = comparison?.comparison

  return (
    <section className="mt-6 grid flex-1 gap-6 xl:grid-cols-[1fr_420px]">
      <div className="grid gap-6 lg:grid-cols-2">
        <CodeBox title="Version 1" value={code} onChange={setCode} />
        <CodeBox title="Version 2" value={code2} onChange={setCode2} />
      </div>
      <aside className="rounded border border-zinc-200 bg-white shadow-panel">
        <div className="border-b border-zinc-200 px-5 py-5">
          <button
            onClick={onCompare}
            disabled={loading !== "" || !code || !code2}
            className="primary-button w-full"
          >
            {loading === "compare" ? (
              <Loader2 className="animate-spin" size={16} />
            ) : (
              <ArrowRightLeft size={16} />
            )}
            Compare Versions
          </button>
        </div>
        <div className="p-5">
          {verdict ? (
            <div className="space-y-4">
              <div className="rounded border border-emerald-200 bg-emerald-50 p-3">
                <p className="text-xs font-medium uppercase tracking-[0.12em] text-emerald-700">
                  Better Version
                </p>
                <p className="mt-1 text-lg font-semibold capitalize text-emerald-950">
                  {verdict.better_version || "Not determined"}
                </p>
              </div>
              <div>
                <p className="text-sm font-semibold">Reasoning</p>
                <ul className="mt-2 space-y-2">
                  {(verdict.reason || []).map((reason) => (
                    <li
                      key={reason}
                      className="rounded border border-zinc-200 bg-zinc-50 p-3 text-sm leading-6 text-zinc-700"
                    >
                      {reason}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ) : (
            <p className="text-sm leading-6 text-zinc-600">
              Add both versions and run the comparison. The backend will audit
              both contracts before returning the verdict.
            </p>
          )}
        </div>
      </aside>
    </section>
  )
}

function CodeBox({ title, value, onChange }) {
  return (
    <section className="flex min-h-[780px] flex-col overflow-hidden rounded border border-zinc-200 bg-white shadow-panel">
      <div className="border-b border-zinc-200 px-5 py-5 text-sm font-semibold">
        {title}
      </div>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        spellCheck="false"
        className="min-h-[700px] flex-1 resize-none bg-[#141414] p-5 font-mono text-[13px] leading-6 text-zinc-100 outline-none"
      />
    </section>
  )
}

function RagCard({ item }) {
  return (
    <InfoCard title="RAG Analysis">
      {item ? (
        <div className="space-y-4">
          <p className="text-sm leading-7 text-zinc-700">
            {item.attack_scenario || "No attack scenario returned."}
          </p>
          <div className="flex flex-wrap gap-2">
            {item.refined_severity && (
              <SeverityBadge severity={item.refined_severity} />
            )}
            <span className="rounded border border-zinc-200 bg-zinc-50 px-2 py-1 text-xs text-zinc-600">
              {item.similar_issues?.length || 0} similar cases
            </span>
          </div>
          <div className="space-y-3">
            {(item.similar_issues || []).slice(0, 3).map((issue) => (
              <div key={`${issue.title}-${issue.issue_id}`} className="rag-case">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium">{issue.title}</p>
                  <SeverityBadge severity={issue.severity} />
                </div>
                <p className="mt-2 line-clamp-3 text-xs leading-5 text-zinc-600">
                  {issue.reason || issue.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <p className="text-sm text-zinc-500">No RAG item matched this finding.</p>
      )}
    </InfoCard>
  )
}

function PocCard({ poc, loading, pocs }) {
  return (
    <InfoCard title="Proof of Concept">
      {loading ? (
        <div className="flex items-center gap-2 text-sm text-zinc-600">
          <Loader2 className="animate-spin" size={16} />
          Generating Foundry tests from the completed audit context.
        </div>
      ) : poc ? (
        <div>
          <div className="mb-3 flex items-center gap-2 text-sm text-emerald-700">
            <CheckCircle2 size={16} />
            {poc.status}
          </div>
          <pre className="code-output">{poc.test_code || "No test returned."}</pre>
        </div>
      ) : pocs.length > 0 ? (
        <p className="text-sm text-zinc-500">
          No PoC was generated for this finding.
        </p>
      ) : (
        <p className="text-sm text-zinc-500">
          Generate PoCs after the audit to reuse the current report and RAG
          analysis.
        </p>
      )}
    </InfoCard>
  )
}

function DetailBlock({ title, children }) {
  return (
    <div>
      <p className="mb-2 text-xs font-medium uppercase tracking-[0.12em] text-zinc-500">
        {title}
      </p>
      <p className="text-sm leading-7 text-zinc-700">{children || "Not provided."}</p>
    </div>
  )
}

function InfoCard({ title, children }) {
  return (
    <div className="rounded border border-zinc-200 bg-zinc-50/70 p-5">
      <p className="mb-4 text-sm font-semibold">{title}</p>
      {children}
    </div>
  )
}

function TokenList({ values }) {
  const list = Array.isArray(values) ? values : values ? [values] : []
  if (list.length === 0) {
    return <span className="text-sm text-zinc-500">None returned</span>
  }
  return (
    <div className="flex flex-wrap gap-2">
      {list.map((value) => (
        <span key={value} className="token">
          {value}
        </span>
      ))}
    </div>
  )
}

function SeverityBadge({ severity, large = false }) {
  const label = severity || "Info"
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded border font-medium ${
        severityStyles[label] || severityStyles.Info
      } ${large ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-[11px]"}`}
    >
      {label}
    </span>
  )
}

function Stat({ label, value, tone = "zinc" }) {
  const tones = {
    zinc: "bg-zinc-50 text-zinc-900",
    orange: "bg-orange-50 text-orange-800",
    amber: "bg-amber-50 text-amber-800",
    sky: "bg-sky-50 text-sky-800",
  }
  return (
    <div className={`rounded border border-zinc-200 p-4 ${tones[tone]}`}>
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-2 text-2xl font-semibold">{value}</p>
    </div>
  )
}

function IconButton({
  onClick,
  disabled,
  icon,
  label,
  spinning = false,
  secondary = false,
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={secondary ? "secondary-button" : "primary-button"}
      title={label}
    >
      {createElement(icon, {
        className: spinning ? "animate-spin" : "",
        size: 16,
      })}
      {label}
    </button>
  )
}

export default App
