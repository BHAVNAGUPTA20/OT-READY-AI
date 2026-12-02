"""Agent 3 — OT-INTERFACE: equipment interface needs vs medical gas and electrical infrastructure."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..ingestion.extract import Claim, ClaimSet, extract_claims
from ..ingestion.parsers import role_docs
from ..models import (AgentRequest, AgentResponse, Classification, DocRole, Evidence, Finding, FindingType)
from ..validation.rules import confidence_for, distinct_values
from ..validation.units import to_canonical
from .base import BaseAgent

C = Classification


@dataclass
class Fact:
    """Resolved value of one parameter from one party: value, all claims, conflict flag."""
    claims: list[Claim]

    @property
    def missing(self) -> bool:
        return not self.claims

    @property
    def conflict(self) -> bool:
        return len(distinct_values([c.value for c in self.claims])) > 1

    @property
    def value(self):
        return self.claims[0].value if self.claims else None

    @property
    def evidence(self) -> list[Evidence]:
        return [c.evidence for c in self.claims]

    @property
    def raw(self) -> str:
        if not self.claims:
            return "Not stated"
        return " vs ".join(v.raw for v in distinct_values([c.value for c in self.claims]))


def _fact(cs: ClaimSet, key: str) -> Fact:
    return Fact(cs.for_key(key))


class InterfaceAgent(BaseAgent):
    name = "OT-INTERFACE"
    version = "0.1.0"
    description = ("Compares equipment interface requirements (gas inlets, inlet pressure, voltage, power, UPS, "
                   "scavenging, network) with medical gas and electrical infrastructure submissions; detects "
                   "conflicts and undocumented dependencies and flags them for qualified engineering review.")
    accepts_roles = [DocRole.VENDOR_TECHNICAL.value, DocRole.INFRA_GAS.value, DocRole.INFRA_ELECTRICAL.value]

    def _run(self, request: AgentRequest, parsed, pack, resp: AgentResponse) -> None:
        room = request.options.room_config or pack.default_room_config
        if not room:
            resp.warnings.append("No room configuration (equipment per theatre) supplied; interface checks skipped.")
            return
        infra = ClaimSet()
        infra_docs = role_docs(parsed, DocRole.INFRA_GAS, DocRole.INFRA_ELECTRICAL)
        for d in infra_docs:
            cs = extract_claims(d, pack)
            infra.claims += cs.claims
            infra.unmatched += cs.unmatched
        if not role_docs(parsed, DocRole.INFRA_GAS):
            resp.warnings.append("No medical gas infrastructure submission supplied.")
        if not role_docs(parsed, DocRole.INFRA_ELECTRICAL):
            resp.warnings.append("No electrical infrastructure submission supplied.")

        vendors: dict[str, ClaimSet] = {}
        for d in role_docs(parsed, DocRole.VENDOR_TECHNICAL):
            if d.vendor_id:
                cs = extract_claims(d, pack)
                v = vendors.setdefault(d.vendor_id, ClaimSet())
                v.claims += cs.claims
        if not vendors:
            resp.warnings.append("No equipment technical submissions supplied.")

        for vendor_id, eq in sorted(vendors.items()):
            self._vendor_checks(vendor_id, eq, infra, room, pack, resp)

    # ------------------------------------------------------------------ helpers
    def _add(self, resp, vendor_id, rid, title, cls, expected, observed, evidence, reasoning, domain,
             ftype=FindingType.INTERFACE_CHECK, confidence=None, root=None):
        conf = confidence if confidence is not None else confidence_for(cls)
        f = Finding(
            agent=self.name, finding_type=ftype, requirement_id=rid, vendor_id=vendor_id, subject_key=rid,
            title=title, classification=cls, expected_value=expected, observed_value=observed,
            evidence=evidence, reasoning=reasoning, confidence=conf,
            requires_engineering_review=cls != C.VERIFIED_COMPLIANT, domain=domain,
            root_cause_party=root or ("compatibility" if cls != C.VERIFIED_COMPLIANT else None))
        if root == "infrastructure":
            # one infrastructure defect affects every vendor: group them as a single issue (dedup D3)
            f.issue_key = f"INFRA|{rid}|{cls.value}|{observed}"
        resp.findings.append(f)

    def _vendor_checks(self, vendor_id: str, eq: ClaimSet, infra: ClaimSet, room: dict, pack, resp) -> None:
        cats = [c for c in room if room[c] > 0 and c in pack.categories]
        label = lambda c: pack.categories[c]["label"]

        # ================= MEDICAL GAS =================
        outlets = _fact(infra, "MG.outlets_per_ot")
        pressure = _fact(infra, "MG.pipeline_pressure")
        need: dict[str, int] = {}
        need_ev: dict[str, list[Evidence]] = {}
        for c in cats:
            inl = _fact(eq, f"{c}.if.gas_inlets")
            if inl.missing:
                # audit fix F9: previously skipped silently, so a gas-consuming device with no stated
                # inlets produced no gas finding at all
                if "if.gas_inlets" in pack.interface_statement_required.get(c, []):
                    self._add(resp, vendor_id, f"IF-GAS-INLETS-{c}", f"{label(c)} gas inlet configuration",
                              C.EVIDENCE_INSUFFICIENT, "Statement of required medical gas inlets", "Not stated", [],
                              f"The submission does not state which medical gases the {label(c).lower()} requires; "
                              "outlet and pressure compatibility cannot be checked.", "medical_gas",
                              FindingType.UNDOCUMENTED_DEPENDENCY, root="vendor")
                continue
            if inl.conflict:
                self._add(resp, vendor_id, f"IF-GAS-INLETS-{c}", f"{label(c)} gas inlets", C.CONFLICTING_EVIDENCE,
                          "Single consistent statement", inl.raw, inl.evidence,
                          "The equipment submission lists different gas inlet configurations.", "medical_gas")
                continue
            for gas in inl.value.items:
                need[gas] = need.get(gas, 0) + room[c]
                need_ev.setdefault(gas, []).extend(inl.evidence)
            # inlet pressure vs pipeline pressure
            ip = _fact(eq, f"{c}.if.inlet_pressure")
            rid = f"IF-GAS-PRESSURE-{c}"
            title = f"{label(c)} inlet pressure vs pipeline pressure"
            if ip.missing or pressure.missing:
                who = "equipment inlet pressure range" if ip.missing else "pipeline pressure at terminal units"
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, ip.raw, pressure.raw,
                          ip.evidence + pressure.evidence, f"The {who} is not stated; compatibility cannot be "
                          "established.", "medical_gas", FindingType.UNDOCUMENTED_DEPENDENCY)
            elif ip.conflict or pressure.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, ip.raw, pressure.raw,
                          ip.evidence + pressure.evidence, "Contradictory pressure statements were found.",
                          "medical_gas")
            else:
                e_lo, e_hi, e_u, _ = ip.value.canonical()
                p_lo, p_hi, p_u, _ = pressure.value.canonical()
                p_hi = p_hi if p_hi is not None else p_lo
                if e_hi is None or e_u != p_u:
                    self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, ip.raw, pressure.raw,
                              ip.evidence + pressure.evidence, "Values are not comparable (range or units).",
                              "medical_gas")
                else:
                    ok = p_lo >= e_lo - 1e-9 and p_hi <= e_hi + 1e-9
                    self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                              f"Equipment accepts {ip.raw}", f"Pipeline supplies {pressure.raw}",
                              ip.evidence + pressure.evidence,
                              f"Pipeline pressure {pressure.raw} {'is' if ok else 'is NOT'} within the equipment "
                              f"inlet range {ip.raw}.", "medical_gas")
        for gas, n in sorted(need.items()):
            rid, title = f"IF-GAS-{gas}", f"{gas} outlets per theatre"
            if outlets.missing:
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, f"≥ {n} {gas} outlet(s)", "Not stated",
                          need_ev[gas], "The gas infrastructure submission does not state outlets per theatre.",
                          "medical_gas", FindingType.UNDOCUMENTED_DEPENDENCY, root="infrastructure")
            elif outlets.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, f"≥ {n} {gas} outlet(s)", outlets.raw,
                          need_ev[gas] + outlets.evidence, "Gas outlet schedules contradict each other.", "medical_gas",
                          root="infrastructure")
            else:
                have = outlets.value.items.get(gas, 0)
                ok = have >= n
                self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                          f"≥ {n} {gas} outlet(s) (equipment in room: {n} device(s) with {gas} inlet)",
                          f"{have} {gas} outlet(s)", need_ev[gas] + outlets.evidence,
                          f"{have} {gas} outlet(s) provided for {n} consuming device(s).", "medical_gas")
        # scavenging dependency — demand aggregated across categories (audit fix D4: previously one
        # finding per requiring category, all with the same ID and each checking only its own quantity)
        agss_need, agss_ev = 0, []
        for c in cats:
            ag = _fact(eq, f"{c}.if.agss_required")
            if not ag.missing and ag.value.flag == "yes":
                agss_need += room[c]
                agss_ev += ag.evidence
        if agss_need:
            agss = _fact(infra, "MG.agss_per_ot")
            rid, title = "IF-GAS-AGSS", "Anaesthetic gas scavenging (AGSS) terminal"
            if agss.missing:
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, f"≥ {agss_need} AGSS terminal(s)",
                          "Not stated", agss_ev, "Equipment requires an AGSS connection, but the gas infrastructure "
                          "submission does not mention AGSS terminals.", "medical_gas",
                          FindingType.UNDOCUMENTED_DEPENDENCY, root="infrastructure")
            elif agss.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, f"≥ {agss_need}", agss.raw,
                          agss_ev + agss.evidence, "Contradictory AGSS statements.", "medical_gas", root="infrastructure")
            else:
                have = agss.value.value or 0
                ok = have >= agss_need
                self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                          f"≥ {agss_need}", agss.raw, agss_ev + agss.evidence,
                          f"{agss.raw} AGSS terminal(s) for {agss_need} device(s) requiring scavenging.", "medical_gas")

        # ================= ELECTRICAL =================
        volt = _fact(infra, "EL.supply_voltage")
        ups_cap = _fact(infra, "EL.ups_capacity")
        ups_out = _fact(infra, "EL.ups_outlets")
        data_out = _fact(infra, "EL.data_outlets")
        ups_devices: list[tuple[str, Fact]] = []
        ups_ev: list[Evidence] = []
        unknown_ups: list[str] = []
        net_devices = 0
        net_ev: list[Evidence] = []
        for c in cats:
            v = _fact(eq, f"{c}.if.voltage")
            rid, title = f"IF-EL-VOLTAGE-{c}", f"{label(c)} rated voltage vs supply"
            if v.missing or volt.missing:
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, v.raw, volt.raw,
                          v.evidence + volt.evidence, "Rated voltage or supply voltage not stated.", "electrical",
                          FindingType.UNDOCUMENTED_DEPENDENCY)
            elif v.conflict or volt.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, v.raw, volt.raw,
                          v.evidence + volt.evidence, "Contradictory voltage statements.", "electrical")
            else:
                e_lo, e_hi, e_u, _ = v.value.canonical()
                s_lo, s_hi, s_u, _ = volt.value.canonical()
                e_hi = e_hi if e_hi is not None else e_lo
                s_hi = s_hi if s_hi is not None else s_lo
                ok = e_u == s_u and s_lo >= e_lo - 1e-9 and s_hi <= e_hi + 1e-9
                self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                          f"Equipment rated {v.raw}", f"Supply {volt.raw}", v.evidence + volt.evidence,
                          f"Supply voltage {volt.raw} {'is' if ok else 'is NOT'} within rated {v.raw}.", "electrical")
            u = _fact(eq, f"{c}.if.ups_required")
            if u.missing:
                unknown_ups.append(c)
                self._add(resp, vendor_id, f"IF-EL-UPS-REQ-{c}", f"{label(c)} UPS requirement",
                          C.EVIDENCE_INSUFFICIENT, "Statement whether UPS-backed supply is required", "Not stated",
                          [], f"The submission does not state whether the {label(c).lower()} requires a UPS-backed "
                          "supply. This dependency must be confirmed.", "electrical", FindingType.UNDOCUMENTED_DEPENDENCY)
            elif u.value.flag == "yes":
                ups_devices.append((c, _fact(eq, f"{c}.if.power")))
                ups_ev += u.evidence
            n = _fact(eq, f"{c}.if.network_required")
            if not n.missing and n.value.flag == "yes":
                net_devices += room[c]
                net_ev += n.evidence

        if ups_devices:
            # UPS capacity
            rid, title = "IF-EL-UPS-CAPACITY", "UPS capacity vs UPS-backed equipment load"
            missing_p = [c for c, p in ups_devices if p.missing]
            conflict_p = [c for c, p in ups_devices if p.conflict]
            ev = list(ups_ev) + [e for _, p in ups_devices for e in p.evidence] + ups_cap.evidence
            if ups_cap.missing or missing_p:
                what = "UPS capacity per theatre" if ups_cap.missing else \
                    "power consumption of " + ", ".join(label(c) for c in missing_p)
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, "Load ≤ UPS capacity",
                          ups_cap.raw, ev, f"The {what} is not stated; the UPS load cannot be checked.", "electrical",
                          FindingType.UNDOCUMENTED_DEPENDENCY)
            elif ups_cap.conflict or conflict_p:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, "Load ≤ UPS capacity", ups_cap.raw, ev,
                          "Contradictory UPS capacity or power consumption statements.", "electrical")
            else:
                load, units_ok = 0.0, True
                parts = []
                for c, p in ups_devices:
                    val, canon, _ = to_canonical(p.value.value or 0, p.value.unit)
                    units_ok &= canon == "VA" and p.value.kind == "number"
                    load += val * room[c]
                    parts.append(f"{room[c]}× {label(c)} {p.value.raw}")
                cap, cap_u, _ = to_canonical(ups_cap.value.value or 0, ups_cap.value.unit)
                if not units_ok or cap_u != "VA":
                    self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, "Load ≤ UPS capacity",
                              ups_cap.raw, ev, "Power is not stated in VA for all devices (W cannot be converted to "
                              "VA without a power factor); engineering calculation required.", "electrical")
                else:
                    ok = load <= cap + 1e-9
                    self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                              f"Load {load:g} VA ({'; '.join(parts)})", f"UPS capacity {ups_cap.raw}", ev,
                              f"Stated UPS-backed load {load:g} VA {'fits within' if ok else 'EXCEEDS'} the stated "
                              f"UPS capacity of {cap:g} VA (nameplate sum; no diversity factor assumed).", "electrical")
            # UPS outlets
            n_ups = sum(room[c] for c, _ in ups_devices)
            rid, title = "IF-EL-UPS-OUTLETS", "UPS-backed socket outlets"
            if ups_out.missing:
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, f"≥ {n_ups}", "Not stated", ups_ev,
                          "UPS-backed outlets per theatre are not stated.", "electrical",
                          FindingType.UNDOCUMENTED_DEPENDENCY, root="infrastructure")
            elif ups_out.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, f"≥ {n_ups}", ups_out.raw,
                          ups_ev + ups_out.evidence, "Contradictory UPS outlet counts in the electrical submission.",
                          "electrical", root="infrastructure")
            else:
                have = ups_out.value.value or 0
                ok = have >= n_ups
                self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                          f"≥ {n_ups}", ups_out.raw, ups_ev + ups_out.evidence,
                          f"{have:g} UPS-backed outlet(s) for {n_ups} device(s) requiring UPS.", "electrical")
        if net_devices:
            rid, title = "IF-EL-DATA", "Network/data outlets for connected equipment"
            if data_out.missing:
                self._add(resp, vendor_id, rid, title, C.EVIDENCE_INSUFFICIENT, f"≥ {net_devices}", "Not stated",
                          net_ev, "Equipment requires a network connection but the electrical submission does not "
                          "mention data outlets.", "electrical", FindingType.UNDOCUMENTED_DEPENDENCY,
                          root="infrastructure")
            elif data_out.conflict:
                self._add(resp, vendor_id, rid, title, C.CONFLICTING_EVIDENCE, f"≥ {net_devices}", data_out.raw,
                          net_ev + data_out.evidence, "Contradictory data outlet counts.", "electrical",
                          root="infrastructure")
            else:
                have = data_out.value.value or 0
                ok = have >= net_devices
                self._add(resp, vendor_id, rid, title, C.VERIFIED_COMPLIANT if ok else C.VERIFIED_NON_COMPLIANT,
                          f"≥ {net_devices}", data_out.raw, net_ev + data_out.evidence,
                          f"{have:g} data outlet(s) for {net_devices} networked device(s).", "electrical")
