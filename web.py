#!/usr/bin/env python3
"""LLM Availability Checker — Web UI with FastAPI."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import AsyncGenerator

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel
from typing import Optional

from checker.config import load_config
from checker.models import CheckStatus, ModelInfo, TestResult
from checker.scanner import scan_all_providers
from checker.tester import test_all_models

app = FastAPI(title="LLM Availability Checker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://127.0.0.1:8501"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ModelSelection(BaseModel):
    provider: str
    model: str


class TestRequest(BaseModel):
    models: Optional[list[ModelSelection]] = None


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

# Shared state for the current session
_scan_results: list[ModelInfo] = []
_test_results: list[TestResult] = []


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>&#x2705;</text></svg>">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LLM Availability Checker</title>
<style>
  :root {
    --bg: #0f1117;
    --surface: #1a1d27;
    --border: #2a2d3a;
    --text: #e4e4e7;
    --text-dim: #71717a;
    --cyan: #22d3ee;
    --green: #4ade80;
    --red: #f87171;
    --yellow: #facc15;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: 'Inter', -apple-system, system-ui, sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
  }
  .container { max-width: 1200px; margin: 0 auto; padding: 2rem; }
  h1 {
    font-size: 1.8rem;
    font-weight: 700;
    margin-bottom: 0.5rem;
    color: var(--cyan);
  }
  .subtitle { color: var(--text-dim); margin-bottom: 2rem; }
  .controls {
    display: flex;
    gap: 1rem;
    margin-bottom: 1.5rem;
    flex-wrap: wrap;
  }
  button {
    padding: 0.6rem 1.5rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text);
    font-size: 0.9rem;
    cursor: pointer;
    transition: all 0.2s;
  }
  button:hover { border-color: var(--cyan); color: var(--cyan); }
  button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
    border-color: var(--border);
    color: var(--text-dim);
  }
  button.primary {
    background: var(--cyan);
    color: var(--bg);
    border-color: var(--cyan);
    font-weight: 600;
  }
  button.primary:hover { background: #06b6d4; }
  .status-bar {
    padding: 0.75rem 1rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    margin-bottom: 1.5rem;
    font-size: 0.85rem;
    color: var(--text-dim);
    min-height: 2.5rem;
  }
  .summary {
    display: flex;
    gap: 1.5rem;
    margin-bottom: 1.5rem;
    flex-wrap: wrap;
  }
  .summary-card {
    padding: 1rem 1.5rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    min-width: 140px;
  }
  .summary-card .num { font-size: 1.8rem; font-weight: 700; }
  .summary-card .label { font-size: 0.8rem; color: var(--text-dim); }
  .num.green { color: var(--green); }
  .num.red { color: var(--red); }
  .num.yellow { color: var(--yellow); }
  .num.cyan { color: var(--cyan); }
  table {
    width: 100%;
    border-collapse: collapse;
    background: var(--surface);
    border-radius: 8px;
    overflow: hidden;
  }
  thead { background: #22252f; }
  th {
    padding: 0.75rem 1rem;
    text-align: left;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-dim);
  }
  td {
    padding: 0.65rem 1rem;
    border-top: 1px solid var(--border);
    font-size: 0.9rem;
  }
  tr:hover td { background: rgba(34, 211, 238, 0.03); }
  .badge {
    display: inline-block;
    padding: 0.15rem 0.6rem;
    border-radius: 4px;
    font-size: 0.75rem;
    font-weight: 600;
  }
  .badge.avail { background: rgba(74, 222, 128, 0.15); color: var(--green); }
  .badge.unavail { background: rgba(248, 113, 113, 0.15); color: var(--red); }
  .badge.error { background: rgba(250, 204, 21, 0.15); color: var(--yellow); }
  .copy-btn {
    padding: 0.2rem 0.5rem;
    font-size: 0.7rem;
    border-radius: 4px;
    background: transparent;
    border: 1px solid var(--border);
    color: var(--text-dim);
    cursor: pointer;
  }
  .copy-btn:hover { border-color: var(--cyan); color: var(--cyan); }
  .error-col {
    max-width: 300px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-dim);
    font-size: 0.8rem;
  }
  .provider-section {
    margin-bottom: 2rem;
    padding: 1rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
  }
  .provider-section h3 {
    color: var(--cyan);
    margin-bottom: 0.5rem;
  }
  .model-count {
    color: var(--text-dim);
    font-size: 0.85rem;
  }
  #selectionArea {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem;
    margin-bottom: 1.5rem;
    max-height: 400px;
    overflow-y: auto;
  }
  .sel-provider {
    margin-bottom: 0.75rem;
  }
  .sel-provider-header {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.3rem 0;
    cursor: pointer;
    color: var(--cyan);
    font-weight: 600;
    font-size: 0.9rem;
  }
  .sel-provider-header:hover { color: #06b6d4; }
  .sel-model {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.2rem 0 0.2rem 1.5rem;
    font-size: 0.85rem;
  }
  .sel-model label { cursor: pointer; }
  .sel-model input[type="checkbox"] {
    accent-color: var(--cyan);
    cursor: pointer;
  }
</style>
</head>
<body>
<div class="container">
  <h1>LLM Availability Checker</h1>
  <p class="subtitle">Scan providers to discover models, then test their availability</p>

  <div class="controls">
    <button class="primary" id="scanBtn" onclick="startScan()">Scan Providers</button>
    <button id="testBtn" onclick="startTest()" disabled>Test All</button>
    <button id="testSelectedBtn" onclick="startTestSelected()" disabled>Test Selected</button>
    <button id="copyAllBtn" onclick="copyAll()" disabled>Copy All Models</button>
    <button id="copyAvailBtn" onclick="copyAvailable()" disabled>Copy Available Only</button>
  </div>

  <div class="status-bar" id="statusBar">Ready. Click "Scan Providers" to begin.</div>

  <div id="selectionArea" style="display:none;">
    <div class="controls" style="margin-bottom:0.5rem;">
      <button onclick="selectAll()">Select All</button>
      <button onclick="deselectAll()">Deselect All</button>
      <span id="selectedCount" style="color:var(--text-dim);font-size:0.85rem;margin-left:0.5rem;">0 selected</span>
    </div>
    <div id="modelSelection"></div>
  </div>

  <div class="summary" id="summary" style="display:none;">
    <div class="summary-card"><div class="num cyan" id="totalModels">0</div><div class="label">Total Models</div></div>
    <div class="summary-card"><div class="num green" id="availCount">0</div><div class="label">Available</div></div>
    <div class="summary-card"><div class="num red" id="unavailCount">0</div><div class="label">Unavailable</div></div>
    <div class="summary-card"><div class="num yellow" id="errorCount">0</div><div class="label">Errors</div></div>
  </div>

  <div id="results"></div>
</div>

<script>
let allResults = [];
let scannedModels = [];

function setStatus(msg) {
  document.getElementById('statusBar').textContent = msg;
}

function esc(s) {
  const d = document.createElement('div');
  d.appendChild(document.createTextNode(s));
  return d.innerHTML;
}

function renderSelection(models) {
  const grouped = {};
  for (const m of models) {
    if (!grouped[m.provider]) grouped[m.provider] = [];
    grouped[m.provider].push(m.model);
  }

  let html = '';
  for (const [provider, providerModels] of Object.entries(grouped).sort()) {
    const pid = 'prov_' + provider.replace(/[^a-zA-Z0-9]/g, '_');
    html += `<div class="sel-provider">
      <div class="sel-provider-header" onclick="toggleProvider('${pid}')">
        <input type="checkbox" id="${pid}" checked onchange="event.stopPropagation();updateProviderModels('${pid}');updateSelectedCount();">
        <span>${esc(provider)}</span>
        <span style="color:var(--text-dim);font-weight:400;font-size:0.8rem;">(${providerModels.length})</span>
      </div>`;
    for (const model of providerModels) {
      const mid = pid + '_' + model.replace(/[^a-zA-Z0-9]/g, '_');
      html += `<div class="sel-model" data-provider="${pid}">
        <input type="checkbox" id="${mid}" class="model-cb" data-provider="${esc(provider)}" data-model="${esc(model)}" checked onchange="updateSelectedCount();">
        <label for="${mid}">${esc(model)}</label>
      </div>`;
    }
    html += '</div>';
  }
  document.getElementById('modelSelection').innerHTML = html;
  document.getElementById('selectionArea').style.display = 'block';
  updateSelectedCount();
}

function toggleProvider(pid) {
  const cb = document.getElementById(pid);
  cb.checked = !cb.checked;
  updateProviderModels(pid);
  updateSelectedCount();
}

function updateProviderModels(pid) {
  const providerCb = document.getElementById(pid);
  const models = document.querySelectorAll(`.sel-model[data-provider="${pid}"] input`);
  models.forEach(m => m.checked = providerCb.checked);
}

function selectAll() {
  document.querySelectorAll('.model-cb').forEach(cb => cb.checked = true);
  document.querySelectorAll('.sel-provider-header input').forEach(cb => cb.checked = true);
  updateSelectedCount();
}

function deselectAll() {
  document.querySelectorAll('.model-cb').forEach(cb => cb.checked = false);
  document.querySelectorAll('.sel-provider-header input').forEach(cb => cb.checked = false);
  updateSelectedCount();
}

function getSelectedModels() {
  const selected = [];
  document.querySelectorAll('.model-cb:checked').forEach(cb => {
    selected.push({ provider: cb.dataset.provider, model: cb.dataset.model });
  });
  return selected;
}

function updateSelectedCount() {
  const count = document.querySelectorAll('.model-cb:checked').length;
  document.getElementById('selectedCount').textContent = count + ' selected';
  document.getElementById('testSelectedBtn').disabled = count === 0;
}

async function startScan() {
  const btn = document.getElementById('scanBtn');
  btn.disabled = true;
  btn.textContent = 'Scanning...';
  document.getElementById('testBtn').disabled = true;
  document.getElementById('testSelectedBtn').disabled = true;
  document.getElementById('selectionArea').style.display = 'none';
  document.getElementById('results').innerHTML = '';
  scannedModels = [];
  allResults = [];

  try {
    const resp = await fetch('/api/scan');
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const lines = buffer.split('\\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = JSON.parse(line.slice(6));
          if (data.type === 'status') {
            setStatus(data.message);
          } else if (data.type === 'provider') {
            appendScanResult(data);
          } else if (data.type === 'done') {
            scannedModels = data.models;
            setStatus(`Scan complete: ${scannedModels.length} models discovered across ${data.provider_count} providers`);
            document.getElementById('testBtn').disabled = false;
            renderSelection(scannedModels);
          }
        }
      }
    }
  } catch (e) {
    setStatus('Error: ' + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Scan Providers';
  }
}

async function runTest(modelsToTest) {
  const scanBtn = document.getElementById('scanBtn');
  const testBtn = document.getElementById('testBtn');
  const testSelBtn = document.getElementById('testSelectedBtn');
  scanBtn.disabled = true;
  testBtn.disabled = true;
  testSelBtn.disabled = true;
  allResults = [];
  setStatus('Testing models...');

  try {
    const resp = await fetch('/api/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ models: modelsToTest }),
    });

    const text = await resp.text();
    const match = text.match(/data: (.+)/);
    if (match) {
      const data = JSON.parse(match[1]);
      if (data.type === 'complete') {
        allResults = data.results;
        renderResults(allResults);
        setStatus(`Test complete: ${data.available} available, ${data.unavailable} unavailable, ${data.errors} errors`);
        document.getElementById('copyAllBtn').disabled = false;
        document.getElementById('copyAvailBtn').disabled = false;
      }
    }
  } catch (e) {
    setStatus('Error: ' + e.message);
  } finally {
    scanBtn.disabled = false;
    testBtn.disabled = false;
    testSelBtn.disabled = false;
    updateSelectedCount();
  }
}

async function startTest() {
  if (scannedModels.length === 0) return;
  document.getElementById('testBtn').textContent = 'Testing...';
  await runTest(null);
  document.getElementById('testBtn').textContent = 'Test All';
}

async function startTestSelected() {
  const selected = getSelectedModels();
  if (selected.length === 0) return;
  document.getElementById('testSelectedBtn').textContent = 'Testing...';
  await runTest(selected);
  document.getElementById('testSelectedBtn').textContent = 'Test Selected';
}

function renderResults(results) {
  const summary = document.getElementById('summary');
  summary.style.display = 'flex';

  const avail = results.filter(r => r.status === 'available').length;
  const unavail = results.filter(r => r.status === 'unavailable').length;
  const errors = results.filter(r => r.status === 'error').length;

  document.getElementById('totalModels').textContent = results.length;
  document.getElementById('availCount').textContent = avail;
  document.getElementById('unavailCount').textContent = unavail;
  document.getElementById('errorCount').textContent = errors;

  const grouped = {};
  for (const r of results) {
    if (!grouped[r.provider]) grouped[r.provider] = [];
    grouped[r.provider].push(r);
  }

  let html = '<table><thead><tr><th>Provider</th><th>Model</th><th>Status</th><th>Latency</th><th>Error</th><th></th></tr></thead><tbody>';
  for (const [provider, models] of Object.entries(grouped).sort()) {
    models.sort((a, b) => {
      const statusOrder = { available: 0, unavailable: 1, error: 2 };
      const sa = statusOrder[a.status] ?? 2;
      const sb = statusOrder[b.status] ?? 2;
      if (sa !== sb) return sa - sb;
      const la = a.latency_ms > 0 ? a.latency_ms : 999999;
      const lb = b.latency_ms > 0 ? b.latency_ms : 999999;
      if (la !== lb) return la - lb;
      return a.model.localeCompare(b.model);
    });
    for (const r of models) {
      const badge = r.status === 'available' ? '<span class="badge avail">Available</span>'
        : r.status === 'unavailable' ? '<span class="badge unavail">Unavailable</span>'
        : '<span class="badge error">Error</span>';
      const latency = r.latency_ms > 0 ? r.latency_ms + 'ms' : '-';
      const errorText = (r.error || '').slice(0, 50);
      const errorTitle = esc((r.error || '').slice(0, 200));
      const error = r.error ? '<span class="error-col" title="' + errorTitle + '">' + esc(errorText) + '</span>' : '';
      const fullName = esc(provider) + '/' + esc(r.model);
      html += `<tr>
        <td>${esc(provider)}</td>
        <td>${esc(r.model)}</td>
        <td>${badge}</td>
        <td style="text-align:right">${latency}</td>
        <td>${error}</td>
        <td><button class="copy-btn" data-copy="${fullName}">Copy</button></td>
      </tr>`;
    }
  }
  html += '</tbody></table>';
  document.getElementById('results').innerHTML = html;

  // Event delegation for copy buttons
  document.getElementById('results').querySelectorAll('.copy-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      navigator.clipboard.writeText(btn.dataset.copy);
    });
  });

  // Auto-scroll to results
  document.getElementById('summary').scrollIntoView({ behavior: 'smooth' });
}

function appendScanResult(data) {
  setStatus(`Scanned ${data.name}: ${data.count} models found`);
}

function copyModel(name) {
  navigator.clipboard.writeText(name);
}

function copyAll() {
  const text = allResults.map(r => r.provider + '/' + r.model).join('\\n');
  navigator.clipboard.writeText(text);
  setStatus('Copied ' + allResults.length + ' model names to clipboard');
}

function copyAvailable() {
  const text = allResults
    .filter(r => r.status === 'available')
    .map(r => r.provider + '/' + r.model)
    .join('\\n');
  navigator.clipboard.writeText(text);
  setStatus('Copied available model names to clipboard');
}
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTML_PAGE


@app.get("/api/scan")
async def api_scan():
    async def event_stream() -> AsyncGenerator[str, None]:
        providers = load_config()
        yield f"data: {json.dumps({'type': 'status', 'message': 'Scanning providers...'})}\n\n"

        provider_results: dict[str, tuple[int | None, str | None]] = {}

        def on_scan(name: str, count: int | None, error: str | None):
            provider_results[name] = (count, error)

        models = await scan_all_providers(providers, callback=on_scan)

        for name, (count, error) in provider_results.items():
            yield f"data: {json.dumps({'type': 'provider', 'name': name, 'count': count or 0, 'error': error})}\n\n"

        yield f"data: {json.dumps({'type': 'done', 'models': [{'provider': m.provider_name, 'model': m.model_id, 'owned_by': m.owned_by} for m in models], 'provider_count': len(provider_results)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/test")
async def api_test(request: Request):
    # Parse body BEFORE starting the stream
    providers = load_config()
    body = TestRequest()
    try:
        raw = await request.json()
        body = TestRequest(**raw)
    except Exception:
        pass

    if body.models:
        models = [
            ModelInfo(model_id=m.model, provider_name=m.provider)
            for m in body.models
        ]
    else:
        models = await scan_all_providers(providers)

    # Run all tests and collect results
    results = await test_all_models(models, providers)

    # Build response with all results at once
    result_data = []
    available = 0
    unavailable = 0
    errors = 0

    for r in results:
        if r.status == CheckStatus.AVAILABLE:
            available += 1
        elif r.status == CheckStatus.UNAVAILABLE:
            unavailable += 1
        else:
            errors += 1
        result_data.append({
            'provider': r.provider_name,
            'model': r.model_id,
            'status': r.status.value,
            'latency_ms': r.latency_ms,
            'error': r.error_message,
        })

    payload = {
        'type': 'complete',
        'available': available,
        'unavailable': unavailable,
        'errors': errors,
        'results': result_data,
    }

    return StreamingResponse(
        iter([f"data: {json.dumps(payload)}\n\n"]),
        media_type="text/event-stream",
    )


if __name__ == "__main__":
    print("Starting LLM Availability Checker Web UI at http://localhost:8501")
    uvicorn.run(app, host="127.0.0.1", port=8501)
