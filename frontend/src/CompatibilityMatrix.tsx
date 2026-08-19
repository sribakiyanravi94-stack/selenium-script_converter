interface CompatibilityEntry {
  product: string
  fileType: string
  format: string
  status: 'tested-passing' | 'tested-failing' | 'untested' | 'known-good'
  notes: string
  testDate?: string
}

const COMPATIBILITY_DATA: CompatibilityEntry[] = [
  // Core formats used in this migration flow only
  {
    product: 'Selenium IDE',
    fileType: '.side',
    format: 'Selenium IDE JSON',
    status: 'known-good',
    notes: 'Native format, fully supported. Direct Selenium IDE exports.',
  },
  {
    product: 'Selenium IDE',
    fileType: '.json',
    format: 'Selenium IDE JSON export',
    status: 'known-good',
    notes: 'Selenium IDE schema JSON is fully supported. Non-Selenium JSON requires dedicated parser.',
  },

  {
    product: 'Selenium WebDriver (Python)',
    fileType: '.py',
    format: 'Python unittest/pytest format',
    status: 'tested-passing',
    testDate: '2026-07-28',
    notes: 'Working in current flow. Supports driver.get, find_element().click/send_keys, text/title assertions, frame switch.',
  },

  {
    product: 'Selenium/Playwright/Puppeteer',
    fileType: '.js/.ts',
    format: 'JavaScript/TypeScript browser automation',
    status: 'tested-passing',
    testDate: '2026-07-28',
    notes: 'Supports common browser actions from Selenium WebDriver JS, Playwright, and Puppeteer scripts.',
  },

  {
    product: 'Generic Manifest',
    fileType: '.json',
    format: 'JSON manifest',
    status: 'tested-passing',
    testDate: '2026-07-28',
    notes: 'Supports name/url/steps/action model.',
  },
  {
    product: 'Generic Manifest',
    fileType: '.csv',
    format: 'CSV manifest',
    status: 'tested-passing',
    testDate: '2026-07-28',
    notes: 'Requires columns: URL, Action, Target, Value.',
  },
  {
    product: 'Generic Manifest',
    fileType: '.yaml/.yml',
    format: 'YAML scenario',
    status: 'tested-passing',
    testDate: '2026-07-28',
    notes: 'Requires name and steps[] with action/selector/value/url/text fields.',
  },
  {
    product: 'Site24x7 Native',
    fileType: '.txt/.py',
    format: 'RBM native script',
    status: 'tested-passing',
    testDate: '2026-07-29',
    notes: 'Parses native begin_step/load_page and converts to Site24x7 import payload.',
  },
  {
    product: 'Archive',
    fileType: '.zip',
    format: 'Batch upload archive',
    status: 'tested-passing',
    testDate: '2026-07-29',
    notes: 'Extracts and converts each supported file in the archive.',
  },
]

export function CompatibilityMatrix() {
  const statusColors = {
    'known-good': 'bg-green-50 border-green-500 text-green-900',
    'tested-passing': 'bg-blue-50 border-blue-500 text-blue-900',
    'tested-failing': 'bg-red-50 border-red-500 text-red-900',
    'untested': 'bg-yellow-50 border-yellow-500 text-yellow-900',
  }

  const statusBadges = {
    'known-good': '✓ Verified',
    'tested-passing': '✓ Works',
    'tested-failing': '✗ Failed',
    'untested': '? Untested',
  }

  const statusOrder = {
    'known-good': 0,
    'tested-passing': 1,
    'tested-failing': 2,
    'untested': 3,
  }

  const sortedData = [...COMPATIBILITY_DATA].sort(
    (a, b) => statusOrder[a.status] - statusOrder[b.status],
  )

  const groupedByProduct = sortedData.reduce(
    (acc, entry) => {
      if (!acc[entry.product]) {
        acc[entry.product] = []
      }
      acc[entry.product].push(entry)
      return acc
    },
    {} as Record<string, CompatibilityEntry[]>,
  )

  return (
    <div className="bg-white rounded-lg shadow p-8">
      <div className="mb-6">
        <h2 className="text-2xl font-bold text-gray-900 mb-2">File Format Compatibility Matrix</h2>
        <p className="text-gray-600 text-sm">
          Supported formats for this migration workflow.
        </p>
      </div>

      {/* Legend */}
      <div className="mb-6 flex flex-wrap gap-4 text-xs">
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 bg-green-500 rounded"></div>
          <span className="font-semibold">Verified — Known working</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 bg-blue-500 rounded"></div>
          <span className="font-semibold">Tested Passing — Confirmed working</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 bg-red-500 rounded"></div>
          <span className="font-semibold">Tested Failing — Not working</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 bg-yellow-500 rounded"></div>
          <span className="font-semibold">Untested — Not yet validated</span>
        </div>
      </div>

      {/* Matrix Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="bg-gray-100 border-b-2 border-gray-300">
              <th className="px-4 py-3 text-left font-semibold text-gray-900">Product</th>
              <th className="px-4 py-3 text-left font-semibold text-gray-900">File Type</th>
              <th className="px-4 py-3 text-left font-semibold text-gray-900">Format</th>
              <th className="px-4 py-3 text-center font-semibold text-gray-900">Status</th>
              <th className="px-4 py-3 text-left font-semibold text-gray-900">Notes</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(groupedByProduct).map(([product, entries]) => (
              <React.Fragment key={product}>
                {entries.map((entry, idx) => (
                  <tr
                    key={`${product}-${entry.fileType}`}
                    className={`border-b border-gray-200 ${
                      statusColors[entry.status]
                    } hover:bg-opacity-75 transition`}
                  >
                    {idx === 0 && (
                      <td
                        rowSpan={entries.length}
                        className="px-4 py-3 font-semibold text-gray-900 border-r border-gray-300"
                      >
                        {product}
                      </td>
                    )}
                    <td className="px-4 py-3 font-mono text-xs">{entry.fileType}</td>
                    <td className="px-4 py-3 text-xs">{entry.format}</td>
                    <td className="px-4 py-3 text-center">
                      <span
                        className={`inline-block px-2 py-1 rounded text-xs font-semibold ${
                          entry.status === 'known-good'
                            ? 'bg-green-200 text-green-900'
                            : entry.status === 'tested-passing'
                            ? 'bg-blue-200 text-blue-900'
                            : entry.status === 'tested-failing'
                            ? 'bg-red-200 text-red-900'
                            : 'bg-yellow-200 text-yellow-900'
                        }`}
                      >
                        {statusBadges[entry.status]}
                      </span>
                      {entry.testDate && (
                        <div className="text-xs text-gray-600 mt-1">{entry.testDate}</div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-gray-700">{entry.notes}</td>
                  </tr>
                ))}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>

      {/* Keep this section intentionally concise */}
    </div>
  )
}

import React from 'react'
export default CompatibilityMatrix
