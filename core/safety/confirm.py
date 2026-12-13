"""Asynchronous user confirmation manager for Winny (Section 8.2 & Phase 2).

For T2/T3 safety tier actions:
1. Orchestrator emits `confirm_request` protocol message to the client over WebSocket.
2. Awaits `confirm_response` event with matching action_id, or times out safely after timeout_seconds.
3. If confirmed, proceeds to tool execution. If rejected or timed out, halts execution safely.
"""

import asyncio
from typing import Any, Awaitable, Callable, Dict, Optional
import structlog
from protocol import make_message

logger = structlog.get_logger("winny.safety.confirm")


class ConfirmationManager:
    def __init__(self):
        self._pending_requests: Dict[str, asyncio.Future[bool]] = {}

    async def request_confirmation(
        self,
        send_fn: Callable[[Dict[str, Any]], Awaitable[None]],
        action_id: str,
        summary: str,
        details: str,
        tier: str = "T2",
        danger_level: str = "medium",
        timeout_seconds: float = 30.0,
    ) -> bool:
        """Send confirm_request to UI and await user response."""
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._pending_requests[action_id] = future

        try:
            # Emit confirm_request to UI
            msg = make_message(
                "confirm_request",
                {
                    "action_id": action_id,
                    "tier": tier,
                    "summary": summary,
                    "details": details,
                    "danger_level": danger_level,
                    "timeout_seconds": timeout_seconds,
                },
            )
            await send_fn(msg)
            logger.info("confirm_request_sent", action_id=action_id, summary=summary)

            # Wait for response with timeout
            confirmed = await asyncio.wait_for(future, timeout=timeout_seconds)
            logger.info("confirm_response_received", action_id=action_id, confirmed=confirmed)
            return confirmed

        except asyncio.TimeoutError:
            logger.warning("confirm_request_timed_out", action_id=action_id)
            return False
        except Exception as e:
            logger.error("confirm_request_failed", action_id=action_id, error=str(e))
            return False
        finally:
            self._pending_requests.pop(action_id, None)

    def resolve_request(self, action_id: str, confirmed: bool) -> bool:
        """Resolve a pending confirmation request from incoming WebSocket message."""
        future = self._pending_requests.get(action_id)
        if future and not future.done():
            future.set_result(confirmed)
            logger.info("confirm_future_resolved", action_id=action_id, confirmed=confirmed)
            return True
        logger.warning("confirm_future_not_found_or_done", action_id=action_id)
        return False

    def cancel_all(self) -> int:
        """Cancel all pending confirmation requests (e.g. on kill switch)."""
        count = 0
        for aid, future in list(self._pending_requests.items()):
            if not future.done():
                future.set_result(False)
                count += 1
        self._pending_requests.clear()
        logger.info("all_confirmations_cancelled", count=count)
        return count


# Global singleton instance
confirmation_manager = ConfirmationManager()
