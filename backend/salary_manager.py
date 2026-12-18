from backend.config import data_file
from backend.policy_engine import MIN_AGENT_SALARY_FLOOR, policy_engine
from backend.transactions import serialized
import asyncio
import math
import threading
from uuid import uuid4
from datetime import datetime, timezone
from typing import Dict, Any, Optional

SALARIES_FILE = data_file("agent_salaries.json")
_lock = threading.RLock()


DEFAULT_AGENT_SALARIES = {
    "CEO": {
        "agent_key": "ceo",
        "role_title": "Chief Executive Officer — Fleet Commander & Store Strategist",
        "current_salary": 500.0,
        "base_market_salary": 500.0,
        "salary_per_100_cycles": 500.0,
        "negotiation_status": "Owner-Decided (Highest in Fleet)",
        "performance_score": 99,
        "salary_period": "Per 100 Cycles (Owner-Set Premium)",
        "owner_decided": True,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "Store Owner",
                "message": "CEO salary is exclusively set by the Store Owner. Current premium rate: ₹500.00 per 100 cycles — the highest in the entire agent fleet. CEO must request salary revision directly from the Store Owner."
            }
        ]
    },
    "Price Manager": {
        "agent_key": "price_manager",
        "role_title": "Head of Dynamic Pricing & Margin Optimization",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 94,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for dynamic pricing & margin governance."
            }
        ]
    },
    "Inventory Manager": {
        "agent_key": "inventory_manager",
        "role_title": "Warehouse Logistics & Stock Velocity Specialist",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 91,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for wholesale restocking & 0-stock audits."
            }
        ]
    },
    "Order Manager": {
        "agent_key": "order_manager",
        "role_title": "Order Lifecycle & SLA Governance Director",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 93,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for <1h order SLA audits."
            }
        ]
    },
    "Finance Manager": {
        "agent_key": "finance_manager",
        "role_title": "Chief Financial Officer & Sole Payment Authority",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 96,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for strict 24h refund oversight & P&L health. Finance Manager is the SOLE payment authority in the fleet."
            }
        ]
    },
    "Dispatcher Agent": {
        "agent_key": "dispatcher",
        "role_title": "Express Fulfillment & Tracking Controller",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 92,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for TRK tracking assignment & express dispatch."
            }
        ]
    },
    "Review and Feedback": {
        "agent_key": "review_manager",
        "role_title": "Customer Sentiment & AI Feedback Lead",
        "current_salary": 50.0,
        "base_market_salary": 50.0,
        "salary_per_100_cycles": 50.0,
        "negotiation_status": "Agreed (CEO Base ₹50/100 Cycles)",
        "performance_score": 90,
        "salary_period": "Per 100 Cycles (Min ₹50)",
        "owner_decided": False,
        "total_earned": 0.0,
        "last_paid_at": None,
        "negotiation_history": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "speaker": "CEO",
                "message": "Compensation established at ₹50.00 per 100 cycles base minimum floor for AI review sentiment intelligence."
            }
        ]
    }
}



from backend.async_store import AsyncJSONStore
from backend.agent_directory import agent_name as canonical_agent_name

class AgentSalaryManager:
    """
    Manages salary scales, performance evaluations, salary negotiations,
    and payroll disbursals for all specialist agents.

    SALARY RULES:
    - CEO salary is EXCLUSIVELY set by the Store Owner. The CEO cannot negotiate its own salary.
    - All other agents negotiate salary with the CEO.
    - Finance Manager processes all actual salary payments from the Treasury.
    """
    def __init__(self, file_path: str = SALARIES_FILE):
        self.file_path = file_path
        self.store = AsyncJSONStore(file_path, default_factory=lambda: dict(DEFAULT_AGENT_SALARIES))
        self._ensure_file()

    def _ensure_file(self):
        data = self.store.get()
        if not data or "CEO" not in data:
            merged = dict(DEFAULT_AGENT_SALARIES)
            if data:
                merged.update(data)
            self.store.set(merged)

    def _read_salaries(self) -> Dict[str, Any]:
        data = self.store.get()
        if not data:
            return DEFAULT_AGENT_SALARIES
        return data

    def _write_salaries(self, data: Dict[str, Any]) -> None:
        self.store.set(data)

    async def _read_salaries_async(self) -> Dict[str, Any]:
        data = await self.store.get_async()
        if not data:
            return DEFAULT_AGENT_SALARIES
        return data

    async def _write_salaries_async(self, data: Dict[str, Any]) -> None:
        await self.store.set_async(data)

    def get_all_salaries(self) -> Dict[str, Any]:
        """Returns all agent salaries and total payroll liability per cycle."""
        salaries = self._read_salaries()
        total_cycle_liability = sum(float(a.get("current_salary", 0.0)) for a in salaries.values())
        salaries_list = []
        for k, v in salaries.items():
            item = dict(v)
            item["agent_name"] = k
            item["role"] = v.get("role_title", "Specialist Agent")
            item["salary_amount"] = round(float(v.get("current_salary", 7000.0)), 2)
            item["owner_decided"] = v.get("owner_decided", False)
            salaries_list.append(item)

        return {
            "success": True,
            "currency": "INR",
            "minimum_salary": MIN_AGENT_SALARY_FLOOR,
            "total_cycle_liability": round(total_cycle_liability, 2),
            "total_payroll_per_cycle": round(total_cycle_liability, 2),
            "agents_count": len(salaries),
            "salaries": salaries_list,
            "salaries_map": salaries
        }

    async def get_all_salaries_async(self) -> Dict[str, Any]:
        """Non-blocking async version of get_all_salaries."""
        salaries = await self._read_salaries_async()
        total_cycle_liability = sum(float(a.get("current_salary", 0.0)) for a in salaries.values())
        salaries_list = []
        for k, v in salaries.items():
            item = dict(v)
            item["agent_name"] = k
            item["role"] = v.get("role_title", "Specialist Agent")
            item["salary_amount"] = round(float(v.get("current_salary", 7000.0)), 2)
            item["owner_decided"] = v.get("owner_decided", False)
            salaries_list.append(item)

        return {
            "success": True,
            "currency": "INR",
            "minimum_salary": MIN_AGENT_SALARY_FLOOR,
            "total_cycle_liability": round(total_cycle_liability, 2),
            "total_payroll_per_cycle": round(total_cycle_liability, 2),
            "agents_count": len(salaries),
            "salaries": salaries_list,
            "salaries_map": salaries
        }


    def get_agent_salary(self, agent_name: str) -> Optional[Dict[str, Any]]:
        salaries = self._read_salaries()
        for k, v in salaries.items():
            if k.lower() == canonical_agent_name(agent_name).lower() or v.get("agent_key", "").lower() == canonical_agent_name(agent_name).lower():
                return v
        return None

    async def get_agent_salary_async(self, agent_name: str) -> Optional[Dict[str, Any]]:
        salaries = await self._read_salaries_async()
        for k, v in salaries.items():
            if k.lower() == canonical_agent_name(agent_name).lower() or v.get("agent_key", "").lower() == canonical_agent_name(agent_name).lower():
                return v
        return None

    @staticmethod
    def _salary_key(salaries, name):
        normalized = canonical_agent_name(name).strip().casefold()
        return next((key for key, entry in salaries.items()
                     if normalized in {key.casefold(), entry.get("agent_key", "").casefold()}), None)

    @staticmethod
    def _add_history(agent, entry):
        history = agent.setdefault("negotiation_history", [])
        history.insert(0, {"timestamp": datetime.now(timezone.utc).isoformat(), **entry})
        del history[25:]

    @staticmethod
    def _set_rate(agent, amount, status):
        agent.update(current_salary=amount, salary_per_100_cycles=amount, negotiation_status=status)

    @serialized
    def update_agent_salary(
        self, agent_name: str, new_salary: float, status: str = "Agreed", actor: str = "CEO", *,
        offer_id: str | None = None,
    ) -> Dict[str, Any]:
        with _lock:
            salaries = self._read_salaries()
            key = self._salary_key(salaries, agent_name)
            if not key:
                return {"success": False, "error": f"Agent '{agent_name}' not found."}
            agent = salaries[key]
            if (key == "CEO" or agent.get("owner_decided")) and actor != "Store Owner":
                return {"success": False, "error": "Only the Store Owner can set this agent's salary."}
            if not math.isfinite(new_salary):
                return {"success": False, "error": "Enter a finite salary amount."}
            amount = round(new_salary, 2)
            policy = policy_engine.validate_salary_modification(key, amount, actor=actor)
            if not policy.allowed:
                return {"success": False, "error": policy.reason}
            if offer_id:
                latest = next(iter(agent.get("negotiation_history", [])), {})
                if latest.get("offer_id") != offer_id or latest.get("final_salary") != amount or not latest.get("awaiting_owner"):
                    return {"success": False, "conflict": True, "error": "This offer has changed. Send a new proposal before confirming."}
            old_salary = agent["current_salary"]
            status = "Owner-Set" if key == "CEO" else status
            self._set_rate(agent, amount, status)
            self._add_history(agent, {
                "speaker": actor,
                "message": f"Set {key}'s salary to ₹{amount:,.2f} per 100 cycles.",
                "old_salary": old_salary,
                "new_salary": amount,
            })
            self._write_salaries(salaries)
            return {"success": True, "agent_name": key, "old_salary": old_salary, "new_salary": amount, "status": status}

    async def negotiate_salary(
        self, agent_name: str, proposed_salary: float, rationale: str = "", speaker: str = "CEO",
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(self._negotiate_salary, agent_name, proposed_salary, rationale, speaker)

    @serialized
    def _negotiate_salary(self, agent_name, proposed_salary, rationale, speaker):
        from backend.admin_agents import message_bus, conversation_history

        with _lock:
            salaries = self._read_salaries()
            key = self._salary_key(salaries, agent_name)
            if not key:
                return {"success": False, "error": f"Agent '{agent_name}' not found for negotiation."}
            agent = salaries[key]
            if key == "CEO":
                return {"success": False, "error": "The Store Owner sets the CEO rate directly in the Treasury panel."}
            if agent.get("owner_decided") and speaker != "Store Owner":
                return {"success": False, "error": "Only the Store Owner can negotiate this agent's salary."}
            if not math.isfinite(proposed_salary):
                return {"success": False, "error": "Enter a finite salary amount."}
            proposal = round(proposed_salary, 2)
            policy = policy_engine.validate_salary_modification(key, proposal, actor=speaker)
            if not policy.allowed:
                return {"success": False, "error": policy.reason}

            current = float(agent["current_salary"])
            market = float(agent.get("base_market_salary", current))
            threshold = round(max(current, market) * 0.9, 2)
            agreed = proposal >= current or proposal >= threshold
            amount = proposal if agreed else max(MIN_AGENT_SALARY_FLOOR, threshold, round((current + proposal) / 2, 2))
            if agreed:
                response = f"I accept ₹{amount:,.2f} per 100 cycles."
            else:
                response = f"My current rate is ₹{current:,.2f} per 100 cycles. I can agree to ₹{amount:,.2f} per 100 cycles."
            awaiting_owner = speaker == "Store Owner"
            status = ("Awaiting Owner Approval" if awaiting_owner else "Agreed") if agreed else "Counteroffer"
            offer_id = uuid4().hex
            if agreed and not awaiting_owner:
                self._set_rate(agent, amount, status)
            else:
                agent["negotiation_status"] = status
            self._add_history(agent, {
                "speaker": speaker, "proposal": proposal, "rationale": rationale,
                "agent_reply": response, "agreed": agreed, "final_salary": amount,
                "offer_id": offer_id, "awaiting_owner": awaiting_owner,
            })
            self._write_salaries(salaries)

        result = {"agent_name": key, "proposed_salary": proposal, "agreed": agreed, "final_salary": amount,
                  "status": status, "agent_response": response, "offer_id": offer_id}
        message_bus.publish(from_agent=key, to_agent=speaker, subject="SALARY_NEGOTIATION_RESPONSE", payload=result)
        conversation_history.add(key, "assistant", response, {"agreed": agreed, "salary": amount})
        return {"success": True, **result}

    @serialized
    def pay_salaries(self, agent_name: Optional[str] = None, actor: str = "CEO") -> Dict[str, Any]:
        """
        Disburses agent salary payments directly from the CEO Treasury Bank Balance.
        Compensation rate is minimum ₹50.0 per 100 cycles decided by CEO.
        CEO salary (₹500/100 cycles) is also paid from Treasury, set by Owner.
        """
        from backend.treasury_manager import treasury_manager
        with _lock:
            salaries = self._read_salaries()
            targets = []
            if agent_name and canonical_agent_name(agent_name).lower() != "all":
                for k, v in salaries.items():
                    if k.lower() == canonical_agent_name(agent_name).lower() or v.get("agent_key", "").lower() == canonical_agent_name(agent_name).lower():
                        targets.append((k, v))
                        break
                if not targets:
                    return {"success": False, "error": f"Agent '{agent_name}' not found for payroll."}
            else:
                targets = list(salaries.items())

            total_payout = sum(max(MIN_AGENT_SALARY_FLOOR, float(v.get("current_salary", MIN_AGENT_SALARY_FLOOR))) for _, v in targets)
            summary = treasury_manager.get_summary()
            current_bank = float(summary.get("bank_balance", 0.0))

            if current_bank < total_payout:
                return {
                    "success": False,
                    "error": f"Insufficient treasury bank balance to disburse payroll of ₹{total_payout:,.2f}. Current balance: ₹{current_bank:,.2f}."
                }

            disbursed = []
            now_iso = datetime.now(timezone.utc).isoformat()

            for name, info in targets:
                sal = max(MIN_AGENT_SALARY_FLOOR, float(info.get("current_salary", MIN_AGENT_SALARY_FLOOR)))
                tx_res = treasury_manager.deduct_salary(
                    agent_name=name,
                    amount=sal,
                    period_info=info.get("salary_period", "Per 100 Cycles (Min ₹50)"),
                    actor=actor
                )
                if tx_res.get("success"):
                    info["last_paid_at"] = now_iso
                    info["total_earned"] = round(float(info.get("total_earned", 0.0)) + sal, 2)
                    disbursed.append({
                        "agent_name": name,
                        "amount_paid": sal,
                        "total_earned": info["total_earned"],
                        "transaction_id": tx_res["transaction"]["id"]
                    })

            self._write_salaries(salaries)

            return {
                "success": True,
                "message": f"Successfully disbursed ₹{total_payout:,.2f} payroll across {len(disbursed)} agents.",
                "total_disbursed": round(total_payout, 2),
                "disbursed_agents": disbursed,
                "new_bank_balance": treasury_manager.get_summary()["bank_balance"]
            }

    def reset_salaries(self) -> Dict[str, Any]:
        """Resets all agent salaries to defaults. CEO stays at ₹500/100 cycles (owner-decided)."""
        with _lock:
            self._write_salaries(DEFAULT_AGENT_SALARIES)
            return {"success": True, "message": "All specialist agent salaries reset to defaults. CEO: ₹500/100 cycles (Owner-decided). Staff: ₹50/100 cycles (CEO base)."}


salary_manager = AgentSalaryManager()
