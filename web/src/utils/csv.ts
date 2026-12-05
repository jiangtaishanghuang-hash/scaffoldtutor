/**
 * CSV 拼装（纯函数，无 DOM 依赖）。
 *
 * 两个容易踩的细节：
 * - 分隔符必须是真实的 CRLF（`\r\n`），写成 `'\\r\\n'` 只会得到一个反斜杠文本；
 * - BOM 必须是字符 U+FEFF（`\uFEFF`），写成 `'\\ufeff'` 则 Excel 会显示乱码。
 */

export type CsvCell = string

export function csvCell(value: CsvCell): string {
  const text = String(value)
  const safe = /^[\u0000-\u0020]*[=+\-@]/.test(text) ? `'${text}` : text
  return `"${safe.replace(/"/g, '""')}"`
}

export function toCsv(rows: ReadonlyArray<ReadonlyArray<CsvCell>>): string {
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}

/** 给 Excel 识别 UTF-8 用；必须是字符本身，不是转义字面量。 */
export const BOM = '\uFEFF'

export function withBom(content: string): string {
  return `${BOM}${content}`
}
