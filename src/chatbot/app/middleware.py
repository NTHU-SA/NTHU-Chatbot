"""HTTP 安全標頭。"""

from fastapi import Request

# API 回應不會被當成頁面渲染：禁止載入任何資源與被嵌入
API_CSP = "default-src 'none'; frame-ancestors 'none'"


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Content-Security-Policy", API_CSP)
    return response
