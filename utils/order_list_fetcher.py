"""从闲鱼卖家订单页发现真实订单 ID。

闲鱼没有公开订单列表 API，因此这里使用其网页自身的卖家订单入口，并只读取
页面产生的网络响应。响应不会落缓存；每次同步都创建新上下文并重新请求。
"""

import asyncio
import json
import re
from typing import Any, Dict, List, Set
from urllib.parse import quote

from loguru import logger
from playwright.async_api import async_playwright

from utils.xianyu_utils import trans_cookies


class OrderListSessionExpired(RuntimeError):
    pass


ORDER_ID_KEYS = {"orderid", "order_id", "bizorderid", "biz_order_id", "mainorderid"}


def extract_order_ids(payload: Any) -> Set[str]:
    """递归提取订单字段，避免把商品 ID、用户 ID 误认作订单。"""
    found: Set[str] = set()

    def walk(value: Any, key: str = "") -> None:
        normalized_key = key.replace("-", "").lower()
        if normalized_key in ORDER_ID_KEYS and value is not None:
            candidate = str(value).strip()
            if re.fullmatch(r"\d{10,30}", candidate):
                found.add(candidate)
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                walk(child_value, str(child_key))
        elif isinstance(value, list):
            for child in value:
                walk(child, key)

    walk(payload)
    return found


async def fetch_seller_order_ids(cookie_string: str, max_pages: int = 3,
                                 headless: bool = True) -> Dict[str, Any]:
    """打开闲鱼卖家订单页并返回页面网络响应中的订单 ID。"""
    order_ids: Set[str] = set()
    api_urls: Set[str] = set()
    expired = False

    deep_link = "fleamarket://account_list_test?type=sell&flutter=true"
    page_url = (
        "https://pages.goofish.com/sharexy?loadingVisible=false&showNavBar=true"
        "&bfs=idlepc.order-sync&url=" + quote(deep_link, safe="")
    )

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            extra_http_headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
        )
        cookies: List[Dict[str, Any]] = []
        for name, value in trans_cookies(cookie_string).items():
            cookies.append({"name": name, "value": value, "domain": ".goofish.com", "path": "/"})
        if cookies:
            await context.add_cookies(cookies)
        page = await context.new_page()

        async def inspect_response(response) -> None:
            nonlocal expired
            url_lower = response.url.lower()
            if "mtop" not in url_lower and "order" not in url_lower and "trade" not in url_lower:
                return
            try:
                payload = await response.json()
            except Exception:
                return
            payload_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            if "FAIL_SYS_SESSION_EXPIRED" in payload_text or "Session过期" in payload_text:
                expired = True
            discovered = extract_order_ids(payload)
            if discovered:
                order_ids.update(discovered)
                api_urls.add(response.url.split("?", 1)[0])

        page.on("response", inspect_response)
        try:
            await page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(4)
            for _ in range(max(1, max_pages)):
                # Flutter/H5 列表都可由滚轮触发下一页；没有下一页时集合保持不变。
                await page.mouse.wheel(0, 2400)
                await asyncio.sleep(2)
            # DOM 链接作为网络解析的补充，不依赖具体接口名。
            html = await page.content()
            order_ids.update(re.findall(r"(?:orderId=|order-detail\?orderId=)(\d{10,30})", html))
        finally:
            await context.close()
            await browser.close()

    if expired:
        raise OrderListSessionExpired("闲鱼登录已过期，请重新登录后再同步订单")
    logger.info(f"卖家订单列表发现 {len(order_ids)} 个订单，来源接口 {len(api_urls)} 个")
    return {"order_ids": sorted(order_ids), "api_urls": sorted(api_urls), "page_url": page_url}
