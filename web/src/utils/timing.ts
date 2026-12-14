/**
 * 表现层用的小工具：等一小段时间。
 * 典型场景：教师端"放行/确认"成功后，先让该行淡出 180ms，再重新拉列表，
 * 否则列表会瞬间替换，"我点的那一行变成了什么"就看不见了。
 */
export function sleep(ms: number): Promise<void> {
  return new Promise<void>((resolve) => {
    window.setTimeout(resolve, ms)
  })
}
