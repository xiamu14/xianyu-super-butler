import asyncio
import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs

from loguru import logger

from db_manager import db_manager


IM_URL = "https://www.goofish.com/im?spm=a21ybx.personal.sidebar.2.18466ac2JVufgC"
AUTO_DELIVERY_TEXT = "我已付款，等待你发货"
COMPLETED_MARKERS = ("确认收货", "交易成功", "交易完成", "已签收")
SHIPPED_MARKERS = ("等待买家收货", "已发货", "宝贝已发出", *COMPLETED_MARKERS)


def _cookies_for_browser(cookies_str: str) -> List[Dict[str, str]]:
    cookies = []
    for part in cookies_str.split("; "):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        cookies.append({
            "name": name.strip(),
            "value": value.strip(),
            "domain": ".goofish.com",
            "path": "/",
        })
    return cookies


def _row_name(row_text: str) -> str:
    return (row_text or "").splitlines()[0].strip()


def _order_from_headinfo(headinfo: Optional[Dict[str, Any]]) -> Dict[str, str]:
    common = ((headinfo or {}).get("data") or {}).get("commonData") or {}
    args = common.get("utArgs") or {}
    status = str(args.get("orderStatus") or "")
    item_pre_info = _item_pre_info(common.get("itemPreInfo"))
    return {
        "order_id": str(common.get("orderId") or args.get("orderId") or ""),
        "item_id": str(common.get("itemId") or ""),
        "order_status": "pending_ship" if status == "2" else "unknown",
        "status_name": str(args.get("orderStatusName") or ""),
        **item_pre_info,
    }


def _item_pre_info(raw: Any) -> Dict[str, str]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "item_title": str(raw.get("title") or ""),
        "item_price": str(raw.get("soldPrice") or ""),
        "item_detail": json.dumps(raw, ensure_ascii=False) if raw else "",
        "is_self": str(raw.get("isSelf") or "").lower(),
    }


def _is_own_item(cookie_id: str, order: Dict[str, str]) -> bool:
    if order.get("is_self") == "false":
        return False
    detail = order.get("item_detail") or ""
    owner_ids = set(re.findall(r"/i\d+/(\d+)/", detail))
    return not owner_ids or str(cookie_id) in owner_ids


def _is_pending_delivery(row_text: str, transcript: str, order: Dict[str, str]) -> bool:
    status_text = f"{row_text}\n{order.get('status_name', '')}"
    if any(marker in status_text for marker in SHIPPED_MARKERS):
        return False
    return (
        order.get("order_status") == "pending_ship"
        or "等待卖家发货" in row_text
        or AUTO_DELIVERY_TEXT in transcript
    )


def _is_shipped(row_text: str, transcript: str, order: Dict[str, str]) -> bool:
    status_text = f"{row_text}\n{transcript}\n{order.get('status_name', '')}"
    return any(marker in status_text for marker in SHIPPED_MARKERS)


def _is_completed(row_text: str, transcript: str, order: Dict[str, str]) -> bool:
    status_text = f"{row_text}\n{transcript}\n{order.get('status_name', '')}"
    return any(marker in status_text for marker in COMPLETED_MARKERS)


def _is_seller_side(cookie_id: str, chat_id: str) -> bool:
    return bool(chat_id and chat_id != cookie_id)


def _amount_from_transcript(transcript: str) -> str:
    match = re.search(r"¥\s*(\d+(?:\.\d{1,2})?)\s*\n含运费", transcript)
    if not match:
        match = re.search(r"\n(\d+(?:\.\d{1,2})?)\s*\+\s*\d+闲鱼币\s*\n含运费", transcript)
    return f"¥{match.group(1)}" if match else ""


def _request_data(post_data: Optional[str]) -> Dict[str, Any]:
    if not post_data:
        return {}
    raw = parse_qs(post_data).get("data", ["{}"])[0]
    try:
        return json.loads(raw)
    except Exception:
        return {}


def _trim_transcript(body_text: str, name: str) -> str:
    if not body_text:
        return ""
    if name:
        first = body_text.find(name)
        second = body_text.find(name, first + len(name)) if first >= 0 else -1
        if second >= 0:
            body_text = body_text[second:]
    return body_text.strip()[:12000]


def _save_history_snapshot(cookie_id: str, chat_id: str, buyer_id: str, item_id: str, content: str) -> bool:
    if not content:
        return False
    with db_manager.lock:
        cursor = db_manager.conn.cursor()
        cursor.execute(
            """
            SELECT id FROM ai_conversations
            WHERE cookie_id = ? AND chat_id = ? AND user_id = ?
              AND role = 'user' AND intent = 'history_sync' AND content = ?
            LIMIT 1
            """,
            (cookie_id, chat_id, buyer_id, content),
        )
        if cursor.fetchone():
            return False
        cursor.execute(
            """
            INSERT INTO ai_conversations
            (cookie_id, chat_id, user_id, item_id, role, content, intent)
            VALUES (?, ?, ?, ?, 'user', ?, 'history_sync')
            """,
            (cookie_id, chat_id, buyer_id, item_id or "unknown", content),
        )
        db_manager.conn.commit()
        return True


async def sync_im_history(
    cookie_id: str,
    cookies_str: str,
    limit: int = 5,
    headless: bool = False,
    upsert_new_orders: bool = True,
) -> Dict[str, Any]:
    from playwright.async_api import async_playwright

    limit = max(1, min(int(limit or 5), 20))
    sessions: List[Dict[str, Any]] = []
    candidates: List[Dict[str, Any]] = []
    snapshots_saved = 0
    orders_upserted = 0

    async with async_playwright() as playwright:
        browser = None
        launch_options = {
            "headless": headless,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        try:
            browser = await playwright.chromium.launch(channel="chrome", **launch_options)
        except Exception as exc:
            logger.warning(f"启动系统 Chrome 失败，回退 Playwright Chromium: {exc}")
            browser = await playwright.chromium.launch(**launch_options)

        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
            ),
        )
        await context.add_cookies(_cookies_for_browser(cookies_str))
        page = await context.new_page()

        headinfo_responses: List[Dict[str, Any]] = []

        async def on_response(response):
            url = response.url
            if "mtop.taobao.idlemessage.pc.session.sync" not in url and "mtop.idle.trade.pc.message.headinfo" not in url:
                return
            try:
                payload = json.loads(await response.text())
            except Exception:
                return
            if "mtop.taobao.idlemessage.pc.session.sync" in url:
                data = payload.get("data") or {}
                incoming_sessions = data.get("sessions") or []
                if len(incoming_sessions) > len(sessions):
                    sessions.clear()
                    sessions.extend(incoming_sessions)
            else:
                headinfo_responses.append({
                    "payload": payload,
                    "request": _request_data(response.request.post_data),
                })

        page.on("response", lambda response: asyncio.create_task(on_response(response)))
        await page.goto(IM_URL, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(5000)

        rows = page.locator('div[class^="conversation-item--"]')
        row_count = await rows.count()
        scan_count = min(row_count, limit)

        for index in range(scan_count):
            row = rows.nth(index)
            row_text = (await row.inner_text()).strip()
            name = _row_name(row_text)
            if "通知消息" in name:
                continue

            headinfo_responses.clear()
            await row.click()
            await page.wait_for_timeout(2500)

            body_text = await page.locator("body").inner_text(timeout=5000)
            transcript = _trim_transcript(body_text, name)
            headinfo_result = headinfo_responses[-1] if headinfo_responses else {}
            headinfo = headinfo_result.get("payload")
            request_data = headinfo_result.get("request") or {}
            chat_id = str(request_data.get("sessionId") or "")
            # ponytail: one-to-one PC IM uses sessionId as the send target; split buyer_id later if group sessions matter.
            buyer_id = chat_id
            order = _order_from_headinfo(headinfo)
            pending = _is_pending_delivery(row_text, transcript, order)
            shipped = _is_shipped(row_text, transcript, order)
            completed = _is_completed(row_text, transcript, order)
            amount = _amount_from_transcript(transcript)

            if chat_id and _save_history_snapshot(cookie_id, chat_id, buyer_id, order["item_id"], transcript):
                snapshots_saved += 1

            own_item = _is_own_item(cookie_id, order)

            if own_item and order["item_id"] and order.get("item_title"):
                db_manager.save_item_basic_info(
                    cookie_id,
                    order["item_id"],
                    item_title=order.get("item_title"),
                    item_price=order.get("item_price"),
                    item_detail=order.get("item_detail"),
                )

            candidate = {
                "name": name,
                "chat_id": chat_id,
                "buyer_id": buyer_id,
                "summary": row_text,
                **order,
                "pending_delivery": pending,
                "shipped": shipped,
                "completed": completed,
            }
            candidates.append(candidate)

            seller_side = own_item and _is_seller_side(cookie_id, chat_id)
            should_save_order = seller_side and (pending or shipped)
            if should_save_order and not upsert_new_orders:
                should_save_order = db_manager.get_order_by_id(order["order_id"]) is not None

            if should_save_order and chat_id and order["order_id"] and order["item_id"]:
                if db_manager.insert_or_update_order(
                    order_id=order["order_id"],
                    item_id=order["item_id"],
                    buyer_id=buyer_id,
                    amount=amount or None,
                    order_status="completed" if completed else "shipped" if shipped else "pending_ship",
                    cookie_id=cookie_id,
                    chat_id=chat_id,
                ):
                    orders_upserted += 1

        await browser.close()

    return {
        "cookie_id": cookie_id,
        "sessions_seen": len(sessions),
        "sessions_scanned": scan_count,
        "snapshots_saved": snapshots_saved,
        "orders_upserted": orders_upserted,
        "candidates": candidates,
    }


if __name__ == "__main__":
    assert _row_name("Janzzy\n等待卖家发货") == "Janzzy"
    assert _order_from_headinfo({"data": {"commonData": {"orderId": "1", "itemId": "2", "utArgs": {"orderStatus": "2"}}}})["order_status"] == "pending_ship"
    assert _item_pre_info('{"title":"小度音箱","soldPrice":"25"}')["item_title"] == "小度音箱"
    assert not _is_pending_delivery("wt童\n等待买家收货\n[你已发货]", AUTO_DELIVERY_TEXT, {"order_status": "unknown", "status_name": "宝贝已发出，买家还没确认收货"})
    assert not _is_seller_side("524720757", "524720757")
    assert _is_seller_side("524720757", "63125191484")
    assert not _is_own_item("524720757", _item_pre_info('{"title":"买入商品","isSelf":"false"}'))
    assert not _is_own_item("524720757", _item_pre_info('{"title":"买入商品","imageInfos":"[{\\"url\\":\\"http://img.alicdn.com/bao/uploaded/i3/2212084365738/a.jpg\\"}]"}'))
    assert _is_own_item("524720757", _item_pre_info('{"title":"卖出商品","imageInfos":"[{\\"url\\":\\"http://img.alicdn.com/bao/uploaded/i3/524720757/a.jpg\\"}]"}'))
