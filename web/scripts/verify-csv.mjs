/**
 * CSV 导出的运行时验证（不是类型验证）。
 *
 * `vue-tsc` 只看类型，看不出导出的字节对不对：引号是否成对、行分隔是不是
 * 真的 CRLF、BOM 是不是 U+FEFF。这里把 `src/utils/csv.ts` 用 TypeScript
 * 编译器转成 ESM 后真的执行一遍断言。
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import ts from 'typescript'

const here = new URL('.', import.meta.url)
const source = await readFile(new URL('../src/utils/csv.ts', here), 'utf8')
const output = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022
  }
}).outputText

const workDir = join(tmpdir(), 'scaffoldtutor-csv-verify')
await mkdir(workDir, { recursive: true })
const modulePath = join(workDir, 'csv.mjs')
await writeFile(modulePath, output, 'utf8')

const { BOM, csvCell, toCsv, withBom } = await import(pathToFileURL(modulePath).href)

const failures = []

function check(name, actual, expected) {
  if (actual !== expected) {
    failures.push(`${name}: 期望 ${JSON.stringify(expected)}，实际 ${JSON.stringify(actual)}`)
  }
}

// 1. 引号要成对翻倍，否则列会错位
check('引号转义', csvCell('他说"停"'), '"他说""停"""')
check('公式前缀安全', csvCell('=1+1'), '"\'=1+1"')
check('空白后的公式前缀安全', csvCell('  @SUM(A1:A2)'), '"\'  @SUM(A1:A2)"')

// 2. 逗号与换行必须被引号包住，而不是被当成分隔符
check('逗号不劈列', csvCell('a,b'), '"a,b"')

// 3. 行分隔是真实 CRLF，不是 `\r\n` 这 4 个字符
const twoRows = toCsv([
  ['回合ID', '分数'],
  ['turn-1', '88']
])
check('CRLF 是字符', twoRows.includes('\r\n'), true)
check('不含反斜杠字面量', twoRows.includes('\\r\\n'), false)
check('行数', twoRows.split('\r\n').length, 2)

// 4. BOM 是 U+FEFF，不是 6 个字符
const withMarker = withBom(twoRows)
check('BOM 码位', withMarker.charCodeAt(0), 0xfeff)
check('BOM 常量', BOM, '\uFEFF')
check('不含 BOM 字面量', withMarker.includes('\\ufeff'), false)

// 5. 空表也要能导出（只有表头）
check('空行数组', toCsv([]), '')

if (failures.length > 0) {
  console.error('CSV 运行时验证失败：')
  for (const line of failures) {
    console.error(`- ${line}`)
  }
  process.exit(1)
}

console.log('CSV 运行时验证通过：引号转义 / CRLF / BOM(U+FEFF) / 空表')
