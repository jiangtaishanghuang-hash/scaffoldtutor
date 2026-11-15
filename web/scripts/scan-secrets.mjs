import { readdir, readFile } from 'node:fs/promises'
import { extname, join } from 'node:path'

const TARGET_DIRS = ['dist', 'src']
const SCAN_EXTENSIONS = new Set([
  '.js',
  '.mjs',
  '.cjs',
  '.ts',
  '.css',
  '.html',
  '.json',
  '.svg'
])

const SECRET_PATTERNS = [
  { name: 'openai 风格密钥', regex: /sk-[A-Za-z0-9]{16,}/ },
  { name: 'api key 赋值', regex: /api[_-]?key\s*[:=]\s*["'][A-Za-z0-9_-]{16,}["']/i },
  { name: 'secret 赋值', regex: /secret\s*[:=]\s*["'][A-Za-z0-9_-]{12,}["']/i },
  { name: 'password 赋值', regex: /password\s*[:=]\s*["'][^"']{6,}["']/i },
  { name: 'Bearer 授权头', regex: /authorization\s*:\s*["']?bearer\s/i },
  { name: '私钥块', regex: /-----BEGIN [A-Z ]*PRIVATE KEY-----/ }
]

async function collectFiles(dir, files = []) {
  let entries
  try {
    entries = await readdir(dir, { withFileTypes: true })
  } catch {
    return files
  }
  for (const entry of entries) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules') {
        continue
      }
      await collectFiles(full, files)
    } else if (SCAN_EXTENSIONS.has(extname(entry.name))) {
      files.push(full)
    }
  }
  return files
}

async function scanFile(file) {
  let content
  try {
    content = await readFile(file, 'utf8')
  } catch {
    return []
  }
  const findings = []
  const lines = content.split(/\r?\n/)
  for (const pattern of SECRET_PATTERNS) {
    for (let index = 0; index < lines.length; index += 1) {
      if (pattern.regex.test(lines[index])) {
        findings.push({
          file,
          line: index + 1,
          rule: pattern.name
        })
      }
    }
  }
  return findings
}

async function main() {
  const files = []
  for (const dir of TARGET_DIRS) {
    await collectFiles(dir, files)
  }

  const findings = []
  for (const file of files) {
    findings.push(...(await scanFile(file)))
  }

  if (findings.length > 0) {
    console.error('[scan-secrets] 检测到疑似密钥，构建已阻断：')
    for (const finding of findings) {
      console.error(`  - ${finding.file}:${finding.line} (${finding.rule})`)
    }
    process.exit(1)
  }

  console.log(`[scan-secrets] 扫描 ${files.length} 个文件，未发现密钥特征。`)
}

main().catch((error) => {
  console.error('[scan-secrets] 扫描脚本异常：', error)
  process.exit(1)
})