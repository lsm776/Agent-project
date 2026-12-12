/**
 * 前端格式化工具
 * 提供 className 合并、时间格式化和查询结果文本转换
 */
export function cn(...classes: Array<string | false | null | undefined>) {
  return classes.filter(Boolean).join(" ");
}

export function formatTime(timestamp: number) {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(timestamp);
}

export function summarizeResult(data: unknown) {
  if (Array.isArray(data)) {
    return data.length > 0 ? `查询完成，共返回 ${data.length} 行结果。` : "查询完成，没有符合条件的数据。";
  }
  if (data && typeof data === "object") {
    return "查询完成，结果如下。";
  }
  return data === null || data === undefined || data === ""
    ? "查询完成，没有返回数据。"
    : `查询完成，结果为 ${String(data)}。`;
}

export function toClipboardText(data: unknown) {
  if (typeof data === "string") return data;
  return JSON.stringify(data, null, 2);
}
