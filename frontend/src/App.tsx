import { useState } from 'react'
import './index.css'
import CompatibilityMatrix from './CompatibilityMatrix'

const STEPS = ['Compatibility', 'Pick Source', 'Upload Files', 'Configure', 'Convert & Validate', 'Select Domain', 'Import', 'Done']

const SITE24X7_DOMAINS = [
  { label: 'US (.com)', value: 'com', endpoint: 'https://www.site24x7.com/api' },
  { label: 'India (.in)', value: 'in', endpoint: 'https://www.site24x7.in/api' },
  { label: 'Europe (.eu)', value: 'eu', endpoint: 'https://www.site24x7.eu/api' },
  { label: 'Australia (.com.au)', value: 'com.au', endpoint: 'https://www.site24x7.com.au/api' },
  { label: 'Japan (.jp)', value: 'jp', endpoint: 'https://www.site24x7.jp/api' },
  { label: 'China (.com.cn)', value: 'com.cn', endpoint: 'https://www.site24x7.com.cn/api' },
]

const RESOLUTIONS = ['1024x768', '1280x720', '1600x900', '1920x1080', '2560x1440']
const BROWSERS = ['Chrome', 'Firefox']
const CHECK_FREQUENCIES = ['1 min', '5 mins', '10 mins', '15 mins', '30 mins', '1 hour']
const LOCATIONS = ['CHN', 'IND', 'USA', 'EU', 'JPY', 'AUS', 'RUS', 'BRA']

interface MonitorConfig {
  pageLoadTimeout: number
  resolution: string
  browser: string
  parallelPolling: boolean
  checkFrequency: string
  locations: string[]
}

interface ProfileItem {
  id: string
  name: string
  realbrowser_compatible?: boolean
}

async function readErrorResponse(response: Response, fallbackMessage: string): Promise<string> {
  const rawText = await response.text()

  if (!rawText) {
    return fallbackMessage
  }

  try {
    return JSON.stringify(JSON.parse(rawText))
  } catch {
    return rawText
  }
}

const DEFAULT_CONFIG: MonitorConfig = {
  pageLoadTimeout: 60,
  resolution: '1600x900',
  browser: 'Chrome',
  parallelPolling: false,
  checkFrequency: '5 mins',
  locations: ['IND'],
}

export default function App() {
  const [currentStep, setCurrentStep] = useState(0)
  const [files, setFiles] = useState<File[]>([])
  const [config, setConfig] = useState<MonitorConfig>(DEFAULT_CONFIG)
  const [results, setResults] = useState<any[]>([])
  const [converting, setConverting] = useState(false)
  const [domain, setDomain] = useState<string>('com')
  const [error, setError] = useState('')
  const [token, setToken] = useState('')
  const [notificationProfileId, setNotificationProfileId] = useState('')
  const [locationProfileId, setLocationProfileId] = useState('')
  const [thresholdProfileId, setThresholdProfileId] = useState('')
  const [fetchingProfiles, setFetchingProfiles] = useState(false)
  const [notificationProfiles, setNotificationProfiles] = useState<ProfileItem[]>([])
  const [locationProfiles, setLocationProfiles] = useState<ProfileItem[]>([])
  const [thresholdProfiles, setThresholdProfiles] = useState<ProfileItem[]>([])
  const [debugPayload, setDebugPayload] = useState<string>('')
  const [sourceType, setSourceType] = useState<'file' | 'api' | null>(null)
  const [apiUrl, setApiUrl] = useState('')
  const [apiAccessToken, setApiAccessToken] = useState('')
  const [apiExtraParams, setApiExtraParams] = useState<{ key: string; value: string }[]>([{ key: '', value: '' }])
  const [apiFetching, setApiFetching] = useState(false)
  const [fetchingToken, setFetchingToken] = useState(false)
  const [showTokenForm, setShowTokenForm] = useState(false)
  const [tokenApiUrl, setTokenApiUrl] = useState('https://accounts.zoho.in/oauth/v2/token')
  const [tokenParams, setTokenParams] = useState<{ key: string; value: string }[]>([
    { key: 'client_id', value: '' },
    { key: 'client_secret', value: '' },
    { key: 'refresh_token', value: '' },
    { key: 'grant_type', value: 'refresh_token' },
  ])

  const handleApiFetch = async () => {
    if (!apiUrl.trim()) {
      setError('Please enter an API URL')
      return
    }
    setApiFetching(true)
    setError('')
    try {
      const extraParams: Record<string, string> = {}
      apiExtraParams.forEach((p) => { if (p.key.trim()) extraParams[p.key.trim()] = p.value })

      const response = await fetch('/api/fetch-and-convert', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: apiUrl, token: apiAccessToken, params: extraParams }),
      })

      if (!response.ok) {
        const details = await readErrorResponse(response, 'Failed to fetch from API')
        throw new Error(details)
      }

      const data = await response.json()
      const urlFileName = apiUrl.split('/').filter(Boolean).pop()?.split('?')[0] || 'api-response'
      setResults([{ fileName: urlFileName, status: 'converted', ...data }])
      setCurrentStep(4)
    } catch (err) {
      setError(`API fetch error: ${err instanceof Error ? err.message : 'Unknown error'}`)
    } finally {
      setApiFetching(false)
    }
  }

  const handleMultipleFiles = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from(e.target.files || [])
    if (selectedFiles.length === 0) return
    setFiles(selectedFiles)
  }

  const handleConvert = async () => {
    if (files.length === 0) return
    setConverting(true)
    setError('')
    setResults([])

    try {
      const convertedResults: any[] = []

      for (const file of files) {
        const isZip = file.name.toLowerCase().endsWith('.zip')

        if (isZip) {
          // Send ZIP to /convert-zip, which extracts and converts every file inside
          const formData = new FormData()
          formData.append('file', file)

          const response = await fetch('/api/convert-zip', {
            method: 'POST',
            body: formData,
          })

          if (!response.ok) {
            const details = await readErrorResponse(response, `Failed to process ZIP: ${file.name}`)
            convertedResults.push({
              fileName: file.name,
              status: 'failed',
              error: details,
              validation: { confidence: 0, grade: 'red', issues: [] },
              source_format: 'Unknown',
              cmm: {},
            })
            continue
          }

          const data = await response.json()
          // data.results is an array of per-file conversion outcomes
          for (const entry of data.results || []) {
            if (entry.status === 'converted') {
              convertedResults.push(entry)
            } else {
              // Failed entries still show up as red in results so user knows which files failed
              convertedResults.push({
                ...entry,
                validation: entry.validation || { confidence: 0, grade: 'red', issues: [] },
                source_format: entry.source_format || 'Unknown',
              })
            }
          }
          if ((data.skipped || []).length > 0) {
            const names = data.skipped.map((s: any) => s.fileName).join(', ')
            setError(`ZIP: ${data.skipped.length} file(s) skipped (unsupported extension): ${names}`)
          }
        } else {
          // Regular single-file conversion
          const formData = new FormData()
          formData.append('file', file)

          const response = await fetch('/api/convert', {
            method: 'POST',
            body: formData,
          })

          if (!response.ok) {
            const details = await readErrorResponse(response, `Failed to convert ${file.name}`)
            convertedResults.push({
              fileName: file.name,
              status: 'failed',
              error: details,
              validation: { confidence: 0, grade: 'red', issues: [] },
              source_format: 'Unknown',
              cmm: {},
            })
          } else {
            const data = await response.json()
            convertedResults.push({ fileName: file.name, status: 'converted', ...data })
          }
        }
      }

      setResults(convertedResults)
      setCurrentStep(4)
    } catch (err) {
      setError(`Error: ${err instanceof Error ? err.message : 'Unknown error'}`)
    } finally {
      setConverting(false)
    }
  }

  const handleRemoveConvertedFile = (fileName: string) => {
    setFiles((prev) => prev.filter((file) => file.name !== fileName))
    setResults((prev) => prev.filter((result) => result.fileName !== fileName))
  }

  const handleDownloadZip = async () => {
    const converted = results.filter((r) => r.status !== 'failed' && (r.side_script || r.rbm_script))
    if (converted.length === 0) return
    const scripts = converted.map((r) => ({
      fileName: r.fileName,
      side_script: r.side_script || null,
      rbm_script: r.rbm_script || null,
    }))
    const response = await fetch('/api/download-scripts-zip', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scripts }),
    })
    if (!response.ok) {
      setError('Failed to generate ZIP. Please try again.')
      return
    }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'converted_scripts.zip'
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleDebugPayload = async () => {
    if (results.length === 0 || !token) return
    setError('')
    setDebugPayload('')
    try {
      const result = results[0]
      const response = await fetch('/api/debug-payload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          data: result,
          domain,
          token,
          notificationProfileId,
          locationProfileId,
          thresholdProfileId,
          config,
        }),
      })
      const data = await response.json()
      if (!response.ok) {
        setError(`Debug payload error: ${JSON.stringify(data)}`)
      } else {
        setDebugPayload(data.payload_json || JSON.stringify(data.payload, null, 2))
      }
    } catch (err) {
      setError(`Debug error: ${err instanceof Error ? err.message : 'Unknown'}`)
    }
  }

  const handleImport = async () => {
    if (results.length === 0 || !token || !notificationProfileId.trim() || !locationProfileId.trim() || !thresholdProfileId.trim()) {
      setError('Please enter Site24x7 auth token, Notification Profile ID, Location Profile ID, Threshold Profile ID, and select at least one file')
      return
    }
    setConverting(true)
    try {
      const importItems = results.map((result) => ({
        data: result,
        domain,
        token,
        notificationProfileId,
        locationProfileId,
        thresholdProfileId,
        config,
      }))

      const response = await fetch('/api/import-bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: importItems, continueOnError: true }),
      })

      const responseData = await response.json()
      if (!response.ok) {
        throw new Error(JSON.stringify(responseData))
      }

      const failed = (responseData.results || []).filter((r: any) => r.status === 'failed')
      if (failed.length > 0) {
        const failedNames = failed
          .map((f: any) => f.fileName || `item-${f.index}`)
          .join(', ')
        throw new Error(`Bulk import completed with ${failed.length} failure(s): ${failedNames}`)
      }

      setCurrentStep(7)
    } catch (err) {
      setError(`Import error: ${err instanceof Error ? err.message : 'Unknown'}`)
    } finally {
      setConverting(false)
    }
  }

  const applyTokenAndFetchProfiles = async (accessToken: string) => {
    setToken(accessToken)
    setFetchingProfiles(true)
    setError('')
    try {
      const profResponse = await fetch('/api/discover-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: accessToken, domain }),
      })
      if (!profResponse.ok) {
        throw new Error(await readErrorResponse(profResponse, 'Failed to fetch profiles'))
      }
      const profData = await profResponse.json()
      const selected = profData.selected || {}
      if (selected.domain) setDomain(selected.domain)
      setNotificationProfiles(selected.notification_profiles || [])
      setLocationProfiles(selected.location_profiles || [])
      setThresholdProfiles(selected.threshold_profiles || [])
      const rec = selected.recommended || {}
      if (rec.notificationProfileId) setNotificationProfileId(rec.notificationProfileId)
      if (rec.locationProfileId) setLocationProfileId(rec.locationProfileId)
      if (rec.thresholdProfileId) setThresholdProfileId(rec.thresholdProfileId)
    } catch (profErr) {
      setError(`Profile fetch error: ${profErr instanceof Error ? profErr.message : 'Unknown'}`)
    } finally {
      setFetchingProfiles(false)
    }
  }

  const handleAutoFetchToken = async () => {
    setFetchingToken(true)
    setError('')
    try {
      const response = await fetch('/api/fetch-site24x7-token', { method: 'POST' })
      if (!response.ok) {
        const err = await readErrorResponse(response, 'Failed to fetch token')
        throw new Error(err)
      }
      const data = await response.json()
      await applyTokenAndFetchProfiles(data.access_token)
    } catch (err) {
      setError(`Token fetch error: ${err instanceof Error ? err.message : 'Unknown'}`)
    } finally {
      setFetchingToken(false)
    }
  }

  const handleGenerateToken = async () => {
    if (!tokenApiUrl.trim()) {
      setError('Please enter a token API URL')
      return
    }
    const paramMap: Record<string, string> = {}
    tokenParams.forEach(({ key, value }) => { if (key.trim()) paramMap[key.trim()] = value })
    setFetchingToken(true)
    setError('')
    try {
      const response = await fetch('/api/generate-oauth-token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: tokenApiUrl, params: paramMap }),
      })
      if (!response.ok) {
        throw new Error(await readErrorResponse(response, 'Failed to generate token'))
      }
      const data = await response.json()
      setShowTokenForm(false)
      await applyTokenAndFetchProfiles(data.access_token)
    } catch (err) {
      setError(`Token generation error: ${err instanceof Error ? err.message : 'Unknown'}`)
    } finally {
      setFetchingToken(false)
    }
  }

  const handleFetchProfiles = async () => {
    if (!token.trim()) {
      setError('Please enter Site24x7 auth token before fetching profiles')
      return
    }

    setFetchingProfiles(true)
    setError('')
    try {
      const response = await fetch('/api/discover-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, domain }),
      })

      if (!response.ok) {
        const err = await readErrorResponse(response, 'Failed to fetch profiles')
        let parsed: any = null
        try {
          parsed = JSON.parse(err)
        } catch {
          parsed = null
        }
        if (parsed && parsed.detail) {
          const detail = parsed.detail
          if (typeof detail === 'string') {
            throw new Error(detail)
          }
          const msg = detail.message || 'Failed to fetch profiles'
          const hint = detail.hint ? ` Hint: ${detail.hint}` : ''
          const failures = Array.isArray(detail.failures) && detail.failures.length > 0
            ? ` Details: ${detail.failures
                .map((f: any) => `${f.domain || 'unknown'}(${f.status_code || 'n/a'})`)
                .join(', ')}`
            : ''
          throw new Error(`${msg}${hint}${failures}`)
        }
        throw new Error(err)
      }

      const data = await response.json()
      const selected = data.selected || {}

      if (selected.domain) {
        setDomain(selected.domain)
      }

      const notif = selected.notification_profiles || []
      const locs = selected.location_profiles || []
      const thresholds = selected.threshold_profiles || []
      setNotificationProfiles(notif)
      setLocationProfiles(locs)
      setThresholdProfiles(thresholds)

      const rec = selected.recommended || {}
      if (rec.notificationProfileId) setNotificationProfileId(rec.notificationProfileId)
      if (rec.locationProfileId) setLocationProfileId(rec.locationProfileId)
      if (rec.thresholdProfileId) setThresholdProfileId(rec.thresholdProfileId)
    } catch (err) {
      setError(`Profile fetch error: ${err instanceof Error ? err.message : 'Unknown error'}`)
    } finally {
      setFetchingProfiles(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100">
      <header className="bg-white shadow">
        <div className="max-w-6xl mx-auto px-6 py-4">
          <h1 className="text-3xl font-bold text-gray-900">Site24x7 Migration Platform</h1>
          <p className="text-gray-600 mt-1">Migrate synthetic monitors at scale with bulk configuration</p>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8">
        {/* Step Indicator */}
        <div className="mb-8 overflow-x-auto">
          <div className="flex justify-between min-w-max">
            {STEPS.map((step, i) => (
              <div key={i} className="flex flex-col items-center flex-shrink-0 w-32">
                <div
                  className={`w-10 h-10 rounded-full flex items-center justify-center font-semibold mb-2 ${
                    i === currentStep
                      ? 'bg-blue-600 text-white'
                      : i < currentStep
                      ? 'bg-green-500 text-white'
                      : 'bg-gray-300 text-gray-600'
                  }`}
                >
                  {i < currentStep ? '✓' : i + 1}
                </div>
                <p className="text-xs text-center text-gray-700">{step}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Error Message */}
        {error && (
          <div className="mb-6 p-4 bg-red-50 border-l-4 border-red-500 rounded">
            <p className="text-red-800">{error}</p>
            <button onClick={() => setError('')} className="text-sm text-red-600 mt-2 underline">
              Dismiss
            </button>
          </div>
        )}

        {/* Step Content */}
        <div className="bg-white rounded-lg shadow p-8">
          {currentStep === 0 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">Step 0: File Format Compatibility Reference</h2>
              <p className="text-gray-600 mb-6">
                Review the essential supported formats before starting migration.
              </p>
              <CompatibilityMatrix />
              <div className="flex gap-3 mt-6">
                <button
                  onClick={() => setCurrentStep(1)}
                  className="px-6 py-2 bg-blue-600 text-white rounded hover:bg-blue-700"
                >
                  Start Migration
                </button>
              </div>
            </div>
          )}

          {currentStep === 1 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">Step 1: Pick Source</h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
                <button
                  onClick={() => { setSourceType('file'); setCurrentStep(2) }}
                  className={`p-6 border-2 rounded-lg hover:border-blue-500 hover:shadow-lg transition text-left ${
                    sourceType === 'file' ? 'border-blue-500 bg-blue-50' : 'border-gray-200'
                  }`}
                >
                  <div className="text-3xl mb-2">📄</div>
                  <p className="font-semibold text-gray-900">Selenium IDE & Scripts</p>
                  <p className="text-sm text-gray-600">.side, .json, .py, .js, .ts, .csv, .yaml, .txt, .zip</p>
                </button>

                <button
                  onClick={() => { setSourceType('file'); setCurrentStep(2) }}
                  className={`p-6 border-2 rounded-lg hover:border-blue-500 hover:shadow-lg transition text-left ${
                    sourceType === 'file' ? 'border-blue-500 bg-blue-50' : 'border-gray-200'
                  }`}
                >
                  <div className="text-3xl mb-2">🔄</div>
                  <p className="font-semibold text-gray-900">Site24x7 Native</p>
                  <p className="text-sm text-gray-600">Backup/migrate .s24x7 scripts</p>
                </button>

                <button
                  onClick={() => setSourceType('api')}
                  className={`p-6 border-2 rounded-lg hover:border-blue-500 hover:shadow-lg transition text-left ${
                    sourceType === 'api' ? 'border-blue-500 bg-blue-50' : 'border-gray-200'
                  }`}
                >
                  <div className="text-3xl mb-2">🔗</div>
                  <p className="font-semibold text-gray-900">API Connection</p>
                  <p className="text-sm text-gray-600">Fetch script via external API endpoint</p>
                </button>
              </div>

              {sourceType === 'api' && (
                <div className="border border-blue-200 rounded-lg p-6 bg-blue-50 space-y-5">
                  <h3 className="text-lg font-semibold text-gray-900">API Source Configuration</h3>

                  {/* API URL */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1">
                      API URL <span className="text-red-500">*</span>
                    </label>
                    <input
                      type="url"
                      value={apiUrl}
                      onChange={(e) => setApiUrl(e.target.value)}
                      placeholder="https://api.example.com/v1/export/script"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-400"
                    />
                    <p className="text-xs text-gray-500 mt-1">The GET endpoint that returns the monitoring script or data.</p>
                  </div>

                  {/* Access Token */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1">Access Token / API Key</label>
                    <input
                      type="password"
                      value={apiAccessToken}
                      onChange={(e) => setApiAccessToken(e.target.value)}
                      placeholder="Bearer token or API key"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-blue-400"
                    />
                    <p className="text-xs text-gray-500 mt-1">Sent as <code className="bg-gray-100 px-1 rounded">Authorization: Bearer &lt;token&gt;</code> header.</p>
                  </div>

                  {/* Additional Parameters (headers) */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <label className="text-sm font-semibold text-gray-700">Additional Headers / Parameters</label>
                      <button
                        onClick={() => setApiExtraParams((prev) => [...prev, { key: '', value: '' }])}
                        className="text-sm px-3 py-1 bg-white border border-gray-300 rounded hover:bg-gray-100"
                      >
                        + Add
                      </button>
                    </div>
                    <div className="space-y-2">
                      {apiExtraParams.map((param, idx) => (
                        <div key={idx} className="flex gap-2 items-center">
                          <input
                            type="text"
                            value={param.key}
                            onChange={(e) => {
                              const updated = [...apiExtraParams]
                              updated[idx] = { ...updated[idx], key: e.target.value }
                              setApiExtraParams(updated)
                            }}
                            placeholder="Header / Param name"
                            className="flex-1 px-3 py-2 border border-gray-300 rounded bg-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-400"
                          />
                          <input
                            type="text"
                            value={param.value}
                            onChange={(e) => {
                              const updated = [...apiExtraParams]
                              updated[idx] = { ...updated[idx], value: e.target.value }
                              setApiExtraParams(updated)
                            }}
                            placeholder="Value"
                            className="flex-1 px-3 py-2 border border-gray-300 rounded bg-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-400"
                          />
                          {apiExtraParams.length > 1 && (
                            <button
                              onClick={() => setApiExtraParams((prev) => prev.filter((_, i) => i !== idx))}
                              className="px-2 py-2 text-red-500 hover:text-red-700 text-lg leading-none"
                              title="Remove"
                            >
                              ×
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                    <p className="text-xs text-gray-500 mt-1">Extra request headers (e.g. X-API-Token, X-Org-Id).</p>
                  </div>

                  <div className="flex gap-3 pt-2">
                    <button
                      onClick={() => setSourceType(null)}
                      className="px-4 py-2 bg-gray-300 text-gray-900 rounded hover:bg-gray-400"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={handleApiFetch}
                      disabled={apiFetching || !apiUrl.trim()}
                      className="px-6 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 font-medium"
                    >
                      {apiFetching ? 'Fetching...' : 'Fetch & Convert'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {currentStep === 2 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">Step 2: Upload Files (Bulk)</h2>
              <p className="text-gray-600 mb-4 text-sm">
                Supported formats: .side, .json, .py, .js, .ts, .csv, .yaml/.yml, .txt, .zip
              </p>
              <div className="border-2 border-dashed border-gray-300 rounded-lg p-8 text-center mb-4">
                <input
                  type="file"
                  accept=".side,.json,.py,.js,.ts,.zip,.csv,.yaml,.yml,.txt"
                  multiple
                  onChange={handleMultipleFiles}
                  className="block w-full"
                  disabled={converting}
                />
                {converting && <p className="mt-3 text-blue-600">Converting...</p>}
                {files.length > 0 && (
                  <div className="mt-3 text-left">
                    <p className="text-green-600 font-semibold mb-2">✓ {files.length} file(s) selected:</p>
                    <ul className="text-sm text-gray-700 space-y-1">
                      {files.map((f) => (
                        <li key={f.name}>• {f.name}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
              <div className="flex gap-3">
                <button
                  onClick={() => setCurrentStep(1)}
                  className="px-4 py-2 bg-gray-300 text-gray-900 rounded hover:bg-gray-400"
                >
                  Back
                </button>
                <button
                  onClick={() => setCurrentStep(3)}
                  disabled={files.length === 0}
                  className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  Next: Configure
                </button>
              </div>
            </div>
          )}

          {currentStep === 3 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">Step 3: Configure Monitoring Settings</h2>
              <p className="text-gray-600 mb-6">Set common configurations for all {files.length} monitor(s)</p>

              <div className="grid grid-cols-2 gap-6 mb-6">
                {/* Page Load Timeout */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Page Load Timeout (seconds)</label>
                  <input
                    type="number"
                    value={config.pageLoadTimeout}
                    onChange={(e) => setConfig({ ...config, pageLoadTimeout: parseInt(e.target.value) })}
                    min="10"
                    max="300"
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                  />
                </div>

                {/* Resolution */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Resolution</label>
                  <select
                    value={config.resolution}
                    onChange={(e) => setConfig({ ...config, resolution: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                  >
                    {RESOLUTIONS.map((res) => (
                      <option key={res} value={res}>
                        {res}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Browser */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Browser</label>
                  <select
                    value={config.browser}
                    onChange={(e) => setConfig({ ...config, browser: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                  >
                    {BROWSERS.map((br) => (
                      <option key={br} value={br}>
                        {br}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Check Frequency */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Check Frequency</label>
                  <select
                    value={config.checkFrequency}
                    onChange={(e) => setConfig({ ...config, checkFrequency: e.target.value })}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                  >
                    {CHECK_FREQUENCIES.map((freq) => (
                      <option key={freq} value={freq}>
                        {freq}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Parallel Polling */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Parallel Polling</label>
                  <div className="flex gap-3">
                    <button
                      onClick={() => setConfig({ ...config, parallelPolling: true })}
                      className={`px-4 py-2 rounded ${
                        config.parallelPolling
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
                      }`}
                    >
                      Yes
                    </button>
                    <button
                      onClick={() => setConfig({ ...config, parallelPolling: false })}
                      className={`px-4 py-2 rounded ${
                        !config.parallelPolling
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
                      }`}
                    >
                      No
                    </button>
                  </div>
                </div>

                {/* Monitoring Locations */}
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Monitoring Locations</label>
                  <div className="flex flex-wrap gap-2">
                    {LOCATIONS.map((loc) => (
                      <button
                        key={loc}
                        onClick={() => {
                          setConfig({
                            ...config,
                            locations: config.locations.includes(loc)
                              ? config.locations.filter((l) => l !== loc)
                              : [...config.locations, loc],
                          })
                        }}
                        className={`px-3 py-1 rounded text-sm ${
                          config.locations.includes(loc)
                            ? 'bg-blue-600 text-white'
                            : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
                        }`}
                      >
                        {loc}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Configuration Summary */}
              <div className="bg-gray-50 p-4 rounded mb-6">
                <p className="font-semibold text-sm mb-2">Configuration Summary:</p>
                <p className="text-xs text-gray-700">
                  {config.pageLoadTimeout}s timeout • {config.resolution} • {config.browser} • {config.checkFrequency} •{' '}
                  {config.parallelPolling ? 'Parallel' : 'Sequential'} • {config.locations.join(', ')}
                </p>
              </div>

              <div className="flex gap-3">
                <button
                  onClick={() => setCurrentStep(2)}
                  className="px-4 py-2 bg-gray-300 text-gray-900 rounded hover:bg-gray-400"
                >
                  Back
                </button>
                <button
                  onClick={handleConvert}
                  disabled={converting}
                  className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  {converting ? 'Converting...' : 'Convert & Continue'}
                </button>
              </div>
            </div>
          )}

          {currentStep === 4 && (
            <div>
              <div className="flex items-center justify-between mb-6">
                <h2 className="text-2xl font-bold text-gray-900">Step 4: Conversion Results</h2>
                {results.some((r) => r.status !== 'failed' && (r.side_script || r.rbm_script)) && (
                  <button
                    onClick={handleDownloadZip}
                    title="Download a single ZIP containing .side and .py files for every converted script — review them before configuring"
                    className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded hover:bg-green-700 text-sm font-medium"
                  >
                    ⬇ Download All as ZIP
                  </button>
                )}
              </div>
              {results.length === 0 ? (
                <div className="bg-yellow-50 border-l-4 border-yellow-500 p-4 rounded mb-6">
                  <p className="text-yellow-800 font-semibold">No files left in Step 4</p>
                  <p className="text-sm text-yellow-700 mt-1">Go back and add files again to continue migration.</p>
                </div>
              ) : (
                <div className="space-y-4 mb-6">
                  {results.map((result, idx) => (
                    <div
                      key={idx}
                      className={`p-4 rounded border-l-4 ${
                        result.status === 'failed'
                          ? 'bg-red-50 border-red-500'
                          : result.validation.grade === 'green'
                          ? 'bg-green-50 border-green-500'
                          : result.validation.grade === 'amber'
                          ? 'bg-yellow-50 border-yellow-500'
                          : 'bg-red-50 border-red-500'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div>
                          <p className="font-semibold">{result.fileName}</p>
                          <p className="text-xs text-gray-600">Parser: {result.source_format || 'Unknown'}</p>
                          {result.status === 'failed' ? (
                            <p className="text-sm text-red-700">Conversion failed</p>
                          ) : (
                            <p className="text-sm">
                              {(result.validation.confidence * 100).toFixed(0)}% confidence — {result.validation.grade.toUpperCase()}
                            </p>
                          )}
                        </div>
                        <button
                          onClick={() => handleRemoveConvertedFile(result.fileName)}
                          className="px-3 py-1 text-xs bg-white text-red-600 border border-red-300 rounded hover:bg-red-50"
                        >
                          Remove file
                        </button>
                      </div>
                      {result.validation.issues.length > 0 && (
                        <details className="mt-2 text-xs">
                          <summary className="cursor-pointer text-gray-600">Issues ({result.validation.issues.length})</summary>
                          <ul className="mt-1 space-y-1 ml-4">
                            {result.validation.issues.slice(0, 3).map((issue: any, i: number) => (
                              <li key={i}>{issue.severity === 'error' ? '✗' : '⚠'} {issue.msg}</li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <div className="flex gap-3">
                <button
                  onClick={() => setCurrentStep(3)}
                  className="px-6 py-2 bg-gray-300 text-gray-900 rounded hover:bg-gray-400"
                >
                  Go Back
                </button>
                <button
                  onClick={() => setCurrentStep(5)}
                  disabled={results.length === 0}
                  className="px-6 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  Continue to Import
                </button>
              </div>
            </div>
          )}

          {currentStep === 5 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">Step 5: Select Site24x7 Domain & Auth</h2>
              <div className="space-y-4 mb-6">
                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Site24x7 Region:</label>
                  <select
                    value={domain}
                    onChange={(e) => setDomain(e.target.value)}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                  >
                    {SITE24X7_DOMAINS.map((d) => (
                      <option key={d.value} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                  <p className="text-xs text-gray-500 mt-1">
                    Endpoint: {SITE24X7_DOMAINS.find((d) => d.value === domain)?.endpoint}
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Site24x7 Auth Token:</label>
                  <div className="flex gap-2">
                    <input
                      type="password"
                      value={token}
                      onChange={(e) => setToken(e.target.value)}
                      placeholder="Enter your Site24x7 OAuth token or API key"
                      className="flex-1 px-4 py-2 border border-gray-300 rounded-lg"
                    />
                    <button
                      onClick={handleAutoFetchToken}
                      disabled={fetchingToken || fetchingProfiles}
                      className="px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:opacity-50 whitespace-nowrap text-sm font-medium"
                      title="Fetch a fresh access token from Zoho OAuth and auto-load profiles"
                    >
                      {fetchingToken ? 'Fetching...' : '⚡ Auto-fetch Token'}
                    </button>
                  </div>
                  {token && (
                    <p className="text-xs text-green-600 mt-1">✓ Token loaded</p>
                  )}
                </div>

                {/* Generate Token form — for customers who need to supply their own OAuth credentials */}
                <div className="border border-gray-200 rounded-lg overflow-hidden">
                  <button
                    onClick={() => setShowTokenForm((v) => !v)}
                    className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 hover:bg-gray-100 text-sm font-medium text-gray-700"
                  >
                    <span>🔑 Don't have a token? Generate one from OAuth credentials</span>
                    <span className="text-gray-400">{showTokenForm ? '▲' : '▼'}</span>
                  </button>

                  {showTokenForm && (
                    <div className="p-4 space-y-3 bg-white">
                      <div>
                        <label className="block text-xs font-semibold text-gray-600 mb-1">Token API URL</label>
                        <input
                          type="text"
                          value={tokenApiUrl}
                          onChange={(e) => setTokenApiUrl(e.target.value)}
                          placeholder="https://accounts.zoho.in/oauth/v2/token"
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm font-mono"
                        />
                      </div>

                      <div>
                        <div className="flex items-center justify-between mb-1">
                          <label className="text-xs font-semibold text-gray-600">Query Parameters</label>
                          <button
                            onClick={() => setTokenParams((p) => [...p, { key: '', value: '' }])}
                            className="text-xs text-indigo-600 hover:underline"
                          >
                            + Add param
                          </button>
                        </div>
                        <div className="space-y-2">
                          {tokenParams.map((param, idx) => (
                            <div key={idx} className="flex gap-2 items-center">
                              <input
                                type="text"
                                value={param.key}
                                onChange={(e) => setTokenParams((p) => p.map((r, i) => i === idx ? { ...r, key: e.target.value } : r))}
                                placeholder="key"
                                className="w-2/5 px-3 py-1.5 border border-gray-300 rounded text-sm font-mono"
                              />
                              <span className="text-gray-400 text-sm">=</span>
                              <input
                                type={param.key.toLowerCase().includes('secret') || param.key.toLowerCase().includes('token') && param.key !== 'grant_type' ? 'password' : 'text'}
                                value={param.value}
                                onChange={(e) => setTokenParams((p) => p.map((r, i) => i === idx ? { ...r, value: e.target.value } : r))}
                                placeholder="value"
                                className="flex-1 px-3 py-1.5 border border-gray-300 rounded text-sm font-mono"
                              />
                              {tokenParams.length > 1 && (
                                <button
                                  onClick={() => setTokenParams((p) => p.filter((_, i) => i !== idx))}
                                  className="text-red-400 hover:text-red-600 text-lg leading-none px-1"
                                  title="Remove"
                                >×</button>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>

                      <button
                        onClick={handleGenerateToken}
                        disabled={fetchingToken || !tokenApiUrl.trim()}
                        className="w-full px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:opacity-50 text-sm font-medium"
                      >
                        {fetchingToken ? 'Generating...' : '⚡ Generate Token & Fetch Profiles'}
                      </button>
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={handleFetchProfiles}
                    disabled={fetchingProfiles || !token.trim()}
                    className="px-4 py-2 bg-indigo-600 text-white rounded hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {fetchingProfiles ? 'Fetching...' : 'Fetch Domain & Profiles'}
                  </button>
                  <p className="text-xs text-gray-600">
                    Uses token to validate region access and auto-fill profile IDs.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Notification Profile ID:</label>
                  {notificationProfiles.length > 0 ? (
                    <select
                      value={notificationProfileId}
                      onChange={(e) => setNotificationProfileId(e.target.value)}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Select Notification Profile</option>
                      {notificationProfiles.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.id})
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      value={notificationProfileId}
                      onChange={(e) => setNotificationProfileId(e.target.value)}
                      placeholder="Enter Site24x7 Notification Profile ID"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    />
                  )}
                  <p className="text-xs text-gray-500 mt-1">
                    Required by Site24x7 monitor creation API for your account.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Location Profile ID:</label>
                  {locationProfiles.length > 0 ? (
                    <select
                      value={locationProfileId}
                      onChange={(e) => setLocationProfileId(e.target.value)}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Select Location Profile</option>
                      {locationProfiles.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.id})
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      value={locationProfileId}
                      onChange={(e) => setLocationProfileId(e.target.value)}
                      placeholder="Enter Site24x7 Location Profile ID"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    />
                  )}
                  <p className="text-xs text-gray-500 mt-1">
                    Required by Site24x7 monitor creation API for REALBROWSER imports.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-semibold text-gray-700 mb-2">Threshold Profile ID:</label>
                  {thresholdProfiles.length > 0 ? (
                    <select
                      value={thresholdProfileId}
                      onChange={(e) => setThresholdProfileId(e.target.value)}
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    >
                      <option value="">Select Threshold Profile</option>
                      {thresholdProfiles.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.id}){p.realbrowser_compatible ? ' - REALBROWSER' : ''}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      value={thresholdProfileId}
                      onChange={(e) => setThresholdProfileId(e.target.value)}
                      placeholder="Enter Site24x7 Threshold Profile ID"
                      className="w-full px-4 py-2 border border-gray-300 rounded-lg"
                    />
                  )}
                  <p className="text-xs text-gray-500 mt-1">
                    Required by your account for REALBROWSER monitor creation.
                  </p>
                </div>

              </div>

              <div className="flex gap-3 flex-wrap">
                <button
                  onClick={() => setCurrentStep(4)}
                  className="px-6 py-2 bg-gray-300 text-gray-900 rounded hover:bg-gray-400"
                >
                  Back
                </button>
                <button
                  onClick={handleDebugPayload}
                  disabled={!token || results.length === 0}
                  className="px-4 py-2 bg-yellow-500 text-white rounded hover:bg-yellow-600 disabled:opacity-50 text-sm"
                >
                  Inspect Payload (Debug)
                </button>
                <button
                  onClick={handleImport}
                  disabled={converting || !token || !notificationProfileId.trim() || !locationProfileId.trim() || !thresholdProfileId.trim()}
                  className="px-6 py-2 bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50"
                >
                  {converting ? 'Importing...' : `Import ${results.length} Monitor(s)`}
                </button>
              </div>
              {debugPayload && (
                <div className="mt-4">
                  <p className="text-xs font-semibold text-gray-700 mb-1">Payload that will be sent to Site24x7 (first file):</p>
                  <pre className="bg-gray-900 text-green-300 text-xs rounded p-3 overflow-auto max-h-64 whitespace-pre-wrap break-all">
                    {debugPayload}
                  </pre>
                  <button onClick={() => setDebugPayload('')} className="text-xs text-gray-500 mt-1 underline">Hide</button>
                </div>
              )}
            </div>
          )}

          {currentStep === 7 && (
            <div>
              <h2 className="text-2xl font-bold mb-6 text-gray-900">✓ Import Complete!</h2>
              <p className="text-green-700 mb-4">
                Successfully imported {results.length} monitor(s) to Site24x7 ({domain.toUpperCase()})
              </p>
              <div className="bg-blue-50 border-l-4 border-blue-500 p-4 mb-6 rounded">
                <p className="font-semibold text-sm mb-2">Applied Configuration:</p>
                <p className="text-xs text-gray-700">
                  • Page Load Timeout: {config.pageLoadTimeout}s
                  <br />
                  • Resolution: {config.resolution}
                  <br />
                  • Browser: {config.browser}
                  <br />
                  • Check Frequency: {config.checkFrequency}
                  <br />
                  • Parallel Polling: {config.parallelPolling ? 'Yes' : 'No'}
                  <br />
                  • Locations: {config.locations.join(', ')}
                </p>
              </div>
              <p className="text-gray-600 mb-6">
                All monitors are now in Site24x7. Log in to your Site24x7 account to verify and manage them.
              </p>
              <button
                onClick={() => {
                  setCurrentStep(0)
                  setFiles([])
                  setResults([])
                  setToken('')
                  setNotificationProfileId('')
                  setLocationProfileId('')
                  setThresholdProfileId('')
                  setConfig(DEFAULT_CONFIG)
                  setError('')
                }}
                className="px-6 py-2 bg-blue-600 text-white rounded hover:bg-blue-700"
              >
                Start New Migration
              </button>
            </div>
          )}
        </div>
      </main>
    </div>
  )
}
