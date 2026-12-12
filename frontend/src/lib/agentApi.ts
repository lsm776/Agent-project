/**
 * 问数接口客户端
 * 以 POST 请求调用后端 SSE 接口，并逐条解析流式事件
 */
import type { AgentEvent } from "../types/agent";

type StreamQueryOptions = {
  signal?: AbortSignal;
  onEvent: (event: AgentEvent) => void;
};

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";

export async function streamQuery(query: string, { signal, onEvent }: StreamQueryOptions) {
  const response = await fetch(`${API_BASE_URL}/api/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
    signal,
  });

  if (!response.ok) {
    throw new Error(`接口请求失败（HTTP ${response.status}）`);
  }
  if (!response.body) {
    throw new Error("浏览器不支持读取流式响应");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatch = (block: string) => {
    const data = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
      .join("\n");
    if (data) onEvent(JSON.parse(data) as AgentEvent);
  };

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });

    let boundary = buffer.search(/\r?\n\r?\n/);
    while (boundary >= 0) {
      const separator = buffer.slice(boundary).match(/^\r?\n\r?\n/)?.[0] ?? "\n\n";
      dispatch(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + separator.length);
      boundary = buffer.search(/\r?\n\r?\n/);
    }

    if (done) break;
  }

  if (buffer.trim()) dispatch(buffer);
}
