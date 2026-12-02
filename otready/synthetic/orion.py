"""PROJECT ORION — synthetic hospital construction project with annotated ground truth.

EVERYTHING here is fictitious: vendors, models, prices and requirement values were invented for
software testing. They are not real equipment specifications, clinical standards or regulatory
requirements. Expected labels are hand-annotated from the scenario design (not produced by running
the system).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .builders import DocxBuilder, PdfBuilder, builder

C, NC, INS, CON = ("VERIFIED_COMPLIANT", "VERIFIED_NON_COMPLIANT", "EVIDENCE_INSUFFICIENT", "CONFLICTING_EVIDENCE")
NOTICE = ("SYNTHETIC DOCUMENT. All names, models, prices and values are fictitious and were created to "
          "demonstrate OT-READY AI. They are not real specifications or clinical standards.")


# ============================================================================ DEV SCENARIO
DEV_SPEC = [
    ("1. Anaesthesia workstations", [
        ("AW-001", "The anaesthesia workstation shall deliver a maximum fresh gas flow of not less than 15 L/min.",
         dict(parameter_key="AW.fresh_gas_flow_max", operator="min", value=15, unit="l/min")),
        ("AW-002", "The tidal volume setting range shall cover 20 mL to 1500 mL.",
         dict(parameter_key="AW.tidal_volume", operator="covers", value=20, value_max=1500, unit="ml")),
        ("AW-003", "The maximum PEEP shall be not less than 20 cmH2O.",
         dict(parameter_key="AW.peep_max", operator="min", value=20, unit="cmh2o")),
        ("AW-004", "The internal battery operating time shall be at least 60 minutes.",
         dict(parameter_key="AW.battery", operator="min", value=60, unit="minutes")),
        ("AW-005", "The anaesthesia workstation shall provide not less than 2 vaporiser positions.",
         dict(parameter_key="AW.vaporiser_positions", operator="min", value=2, unit="count")),
        ("AW-006", "The anaesthesia workstation shall include integrated anaesthetic agent monitoring.",
         dict(parameter_key="AW.agent_monitoring", operator="present")),
        ("AW-007", "The anaesthesia workstation shall support pressure control ventilation.",
         dict(parameter_key="AW.pcv_mode", operator="present")),
        ("AW-008", "The anaesthesia workstation shall be compatible with the hospital's existing anaesthesia "
                   "information system.", None),
        ("AW-A01", "Each anaesthesia workstation shall be supplied with medical gas supply hoses for all "
                   "connected gases.", dict(parameter_key="AW.acc.gas_hoses", operator="present")),
        ("AW-A02", "Each anaesthesia workstation shall be supplied with a reusable breathing circuit set.",
         dict(parameter_key="AW.acc.breathing_circuit", operator="present")),
        ("AW-A03", "Each anaesthesia workstation shall be supplied with a CO2 absorber canister.",
         dict(parameter_key="AW.acc.absorber", operator="present")),
    ]),
    ("2. Ventilators", [
        ("VT-001", "The ventilator tidal volume setting range shall cover 20 mL to 2000 mL.",
         dict(parameter_key="VT.tidal_volume", operator="covers", value=20, value_max=2000, unit="ml")),
        ("VT-002", "The ventilator shall deliver a peak inspiratory flow of not less than 120 L/min.",
         dict(parameter_key="VT.peak_flow", operator="min", value=120, unit="l/min")),
        ("VT-003", "The ventilator battery operating time shall be not less than 120 minutes.",
         dict(parameter_key="VT.battery", operator="min", value=120, unit="minutes")),
        ("VT-004", "The ventilator shall support non-invasive ventilation.",
         dict(parameter_key="VT.niv", operator="present")),
        ("VT-005", "The device weight of the ventilator shall not exceed 50 kg.",
         dict(parameter_key="VT.weight", operator="max", value=50, unit="kg")),
        ("VT-A01", "Each ventilator shall be supplied with a test lung.",
         dict(parameter_key="VT.acc.test_lung", operator="present")),
    ]),
    ("3. Patient monitors", [
        ("PM-001", "The patient monitor display size shall be not less than 15 inches.",
         dict(parameter_key="PM.display_size", operator="min", value=15, unit="inches")),
        ("PM-002", "The patient monitor battery operating time shall be at least 60 minutes.",
         dict(parameter_key="PM.battery", operator="min", value=60, unit="minutes")),
        ("PM-003", "The patient monitor shall include integrated EtCO2 monitoring.",
         dict(parameter_key="PM.etco2", operator="present")),
        ("PM-004", "The patient monitor shall provide not less than 2 invasive pressure channels.",
         dict(parameter_key="PM.ibp_channels", operator="min", value=2, unit="count")),
        ("PM-005", "The patient monitor shall support HL7 data export.",
         dict(parameter_key="PM.hl7", operator="present")),
        ("PM-A01", "Each patient monitor shall be supplied with a reusable SpO2 sensor.",
         dict(parameter_key="PM.acc.spo2_sensor", operator="present")),
    ]),
    ("4. Documentation", [
        ("DOC-001", "The vendor shall submit the technical service manual for each offered device.",
         dict(parameter_key="DOC.service_manual", operator="submitted")),
        ("DOC-002", "The vendor shall submit a declaration of conformity for each offered device.",
         dict(parameter_key="DOC.conformity", operator="submitted")),
        ("DOC-003", "The vendor shall submit a user training plan.",
         dict(parameter_key="DOC.training_plan", operator="submitted")),
    ]),
    ("5. Commercial scope", [
        ("SC-001", "Installation of all equipment shall be included in the offered price.",
         dict(parameter_key="SC.installation", operator="included")),
        ("SC-002", "Testing and commissioning shall be included in the offered price.",
         dict(parameter_key="SC.commissioning", operator="included")),
        ("SC-003", "Clinical user training shall be included in the offered price.",
         dict(parameter_key="SC.training", operator="included")),
        ("SC-004", "The warranty period shall be not less than 24 months from the date of commissioning.",
         dict(parameter_key="SC.warranty", operator="min", value=24, unit="months")),
        ("SC-005", "Preventive maintenance during warranty shall be included in the offered price.",
         dict(parameter_key="SC.pm_warranty", operator="included")),
    ]),
]

# Vendor technical submissions: (label, value, ground-truth key)
DEV_VENDORS: dict[str, dict[str, Any]] = {
    "VENDOR-ALPHA": {
        "tech_file": "alpha_technical_submission.pdf", "quote_file": "alpha_quotation.docx",
        "models": {"AW": "AX-100", "VT": "AV-200", "PM": "AM-300"},
        "tech": {
            "AW": [("Maximum fresh gas flow", "18 L/min", "AW.fresh_gas_flow_max"),
                   ("Tidal volume range", "20 - 1500 mL", "AW.tidal_volume"),
                   ("Maximum PEEP", "30 cmH2O", "AW.peep_max"),
                   ("Battery backup duration", "90 min", "AW.battery"),
                   ("Vaporiser positions", "2", "AW.vaporiser_positions"),
                   ("Integrated anaesthetic agent monitoring", "Yes", "AW.agent_monitoring"),
                   ("Pressure control ventilation", "Standard", "AW.pcv_mode")],
            "VT": [("Tidal volume range", "20 - 2000 mL", "VT.tidal_volume"),
                   ("Peak inspiratory flow", "150 L/min", "VT.peak_flow"),
                   ("Battery backup duration", "2 h", "VT.battery"),
                   ("Non-invasive ventilation", "Yes", "VT.niv"),
                   ("Device weight", "42 kg", "VT.weight")],
            "PM": [("Display size", "15.6 inch", "PM.display_size"),
                   ("Battery backup duration", "60 min", "PM.battery"),
                   ("Integrated EtCO2 monitoring", "Integrated", "PM.etco2"),
                   ("Invasive pressure channels", "4", "PM.ibp_channels"),
                   ("HL7 data export", "Supported", "PM.hl7")],
        },
        "interface": {
            "AW": [("Medical gas inlets", "O2, AIR, N2O"), ("Gas inlet pressure range", "2.8 - 6.0 bar"),
                   ("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "500 VA"),
                   ("UPS-backed supply required", "Yes"), ("AGSS connection required", "Yes"),
                   ("Network connection required", "No")],
            "VT": [("Medical gas inlets", "O2, AIR"), ("Gas inlet pressure range", "2.8 - 6.0 bar"),
                   ("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "300 VA"),
                   ("UPS-backed supply required", "Yes"), ("Network connection required", "No")],
            "PM": [("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "150 VA"),
                   ("UPS-backed supply required", "Yes"), ("Network connection required", "Yes (Ethernet)")],
        },
        "accessories": {"AW": [("Medical gas supply hoses (O2, AIR, N2O), 5 m", "AW.acc.gas_hoses"),
                               ("Reusable breathing circuit set", "AW.acc.breathing_circuit"),
                               ("CO2 absorber canister", "AW.acc.absorber")],
                        "VT": [("Test lung", "VT.acc.test_lung")],
                        "PM": [("Reusable SpO2 sensor", "PM.acc.spo2_sensor")]},
        "optional_accessories": {},
        "documents": [("Technical service manual", "Enclosed", "DOC.service_manual"),
                      ("Declaration of conformity", "Enclosed", "DOC.conformity"),
                      ("User training plan", "To be provided after award", "DOC.training_plan")],
        "summary": [("Anaesthesia workstation - battery backup duration", "90 min", "AW.battery")],
        "quote": {
            "items": [("Anaesthesia workstation AX-100 (synthetic)", 6, 38000),
                      ("Ventilator AV-200 (synthetic)", 6, 27000), ("Patient monitor AM-300 (synthetic)", 6, 9500)],
            "scope": [("Installation", "Included", "SC.installation"),
                      ("Testing and commissioning", "Included", "SC.commissioning"),
                      ("Clinical user training", "Included (2 sessions per theatre)", "SC.training"),
                      ("Warranty period", "24 months", "SC.warranty"),
                      ("Preventive maintenance during warranty", "Included", "SC.pm_warranty")],
            "accessories": [("Medical gas supply hoses", "AW.acc.gas_hoses"),
                            ("Reusable breathing circuit set", "AW.acc.breathing_circuit"),
                            ("CO2 absorber canister", "AW.acc.absorber"), ("Test lung", "VT.acc.test_lung"),
                            ("Reusable SpO2 sensor", "PM.acc.spo2_sensor")],
            "accessory_lines": [],
            "notes": ["Delivery period is 12 weeks from receipt of order.",
                      "Prices exclude medical gas supply hoses, which are to be supplied by others."],
        },
    },
    "VENDOR-BRAVO": {
        "tech_file": "bravo_technical_submission.docx", "quote_file": "bravo_quotation.docx",
        "models": {"AW": "BX-1", "VT": "BV-2", "PM": "BM-3"},
        "tech": {
            "AW": [("Maximum fresh gas flow", "12 L/min", "AW.fresh_gas_flow_max"),
                   ("Tidal volume range", "50 - 1500 mL", "AW.tidal_volume"),
                   ("Maximum PEEP", "25 hPa", "AW.peep_max"),
                   ("Battery backup duration", "45 min", "AW.battery"),
                   ("Vaporiser positions", "2", "AW.vaporiser_positions"),
                   ("Integrated anaesthetic agent monitoring", "Optional", "AW.agent_monitoring"),
                   ("Pressure control ventilation", "Yes", "AW.pcv_mode")],
            "VT": [("Tidal volume range", "20 - 2000 mL", "VT.tidal_volume"),
                   ("Peak inspiratory flow", "100 L/min", "VT.peak_flow"),
                   ("Battery backup duration", "120 min", "VT.battery"),
                   ("Non-invasive ventilation", "Not available", "VT.niv"),
                   ("Device weight", "55 kg", "VT.weight")],
            "PM": [("Display size", "12.1 inch", "PM.display_size"),
                   ("Integrated EtCO2 monitoring", "Yes", "PM.etco2"),
                   ("Invasive pressure channels", "2", "PM.ibp_channels"),
                   ("HL7 data export", "Yes", "PM.hl7")],
        },
        "interface": {
            "AW": [("Medical gas inlets", "O2, AIR, N2O"), ("Gas inlet pressure range", "3.0 - 4.2 bar"),
                   ("Rated supply voltage", "220 - 240 V"), ("Rated power consumption", "800 VA"),
                   ("UPS-backed supply required", "Yes"), ("AGSS connection required", "Yes")],
            "VT": [("Medical gas inlets", "O2, AIR"), ("Gas inlet pressure range", "2.8 - 6.0 bar"),
                   ("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "600 VA"),
                   ("UPS-backed supply required", "Yes")],
            "PM": [("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "150 VA"),
                   ("UPS-backed supply required", "Yes"), ("Network connection required", "Yes")],
        },
        "accessories": {"AW": [("Medical gas supply hoses", "AW.acc.gas_hoses")],
                        "VT": [("Test lung", "VT.acc.test_lung")],
                        "PM": [("Reusable SpO2 sensor", "PM.acc.spo2_sensor")]},
        "optional_accessories": {"AW": [("Reusable breathing circuit set", "AW.acc.breathing_circuit")]},
        "documents": [("Technical service manual", "Enclosed", "DOC.service_manual"),
                      ("Declaration of conformity", "Enclosed", "DOC.conformity"),
                      ("User training plan", "Enclosed", "DOC.training_plan")],
        "summary": [],
        "quote": {
            "items": [("Anaesthesia workstation BX-1 (synthetic)", 6, 31000),
                      ("Ventilator BV-2 (synthetic)", 6, 22500), ("Patient monitor BM-3 (synthetic)", 6, 7800)],
            "scope": [("Installation", "Included", "SC.installation"),
                      ("Testing and commissioning", "Excluded", "SC.commissioning"),
                      ("Clinical user training", "Included", "SC.training"),
                      ("Warranty period", "12 months", "SC.warranty")],
            "accessories": [("Medical gas supply hoses", "AW.acc.gas_hoses"), ("Test lung", "VT.acc.test_lung"),
                            ("Reusable SpO2 sensor", "PM.acc.spo2_sensor")],
            "accessory_lines": [("Reusable breathing circuit set", "Optional extra", "AW.acc.breathing_circuit")],
            "notes": ["Installation excludes any modification to ceiling pendants.",
                      "Warranty excludes consumables and batteries."],
        },
    },
    "VENDOR-CHARLIE": {
        "tech_file": "charlie_technical_submission.pdf", "quote_file": "charlie_quotation.docx",
        "models": {"AW": "C-AW9", "VT": "C-V7", "PM": "C-M5"},
        "tech": {
            "AW": [("Maximum fresh gas flow", "15 L/min", "AW.fresh_gas_flow_max"),
                   ("Maximum PEEP", "20 cmH2O", "AW.peep_max"),
                   ("Battery backup duration", "60 min", "AW.battery"),
                   ("Vaporizer mounts", "3", "AW.vaporiser_positions"),
                   ("Agent gas monitoring", "Integrated", "AW.agent_monitoring")],
            "VT": [("Tidal volume range", "20 - 2000 mL", "VT.tidal_volume"),
                   ("Peak inspiratory flow", "180 L/min", "VT.peak_flow"),
                   ("Battery runtime", "3 h", "VT.battery"),
                   ("Non-invasive ventilation", "Yes", "VT.niv"),
                   ("Device weight", "38 kg", "VT.weight")],
            "PM": [("Display size", "17 inch", "PM.display_size"),
                   ("Battery backup duration", "90 min", "PM.battery"),
                   ("Capnography", "Optional", "PM.etco2"),
                   ("Invasive pressure channels", "2", "PM.ibp_channels"),
                   ("HL7 interface", "Yes", "PM.hl7")],
        },
        "interface": {
            "AW": [("Medical gas inlets", "O2, AIR"), ("Gas inlet pressure range", "2.8 - 6.0 bar"),
                   ("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "450 W"),
                   ("UPS-backed supply required", "Yes"), ("AGSS connection required", "Yes")],
            "VT": [("Medical gas inlets", "O2, AIR"), ("Gas inlet pressure range", "2.8 - 6.0 bar"),
                   ("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "250 VA"),
                   ("UPS-backed supply required", "Yes")],
            "PM": [("Rated supply voltage", "100 - 240 V"), ("Rated power consumption", "120 VA"),
                   ("Network connection required", "Yes")],
        },
        "accessories": {"AW": [("Reusable breathing circuit set", "AW.acc.breathing_circuit"),
                               ("CO2 absorber canister", "AW.acc.absorber")],
                        "PM": [("Reusable SpO2 sensor", "PM.acc.spo2_sensor")]},
        "optional_accessories": {},
        "documents": [("Technical service manual", "On request", "DOC.service_manual"),
                      ("Declaration of conformity", "Enclosed", "DOC.conformity")],
        "summary": [("Anaesthesia workstation - maximum PEEP", "15 cmH2O", "AW.peep_max"),
                    ("Ventilator - peak inspiratory flow", "160 L/min", "VT.peak_flow")],
        "quote": {
            "items": [("Anaesthesia workstation C-AW9 (synthetic)", 6, 35500),
                      ("Ventilator C-V7 (synthetic)", 6, 25000), ("Patient monitor C-M5 (synthetic)", 6, 8900)],
            "scope": [("Installation", "Included", "SC.installation"),
                      ("Testing and commissioning", "Included", "SC.commissioning"),
                      ("Clinical user training", "Included", "SC.training"),
                      ("Warranty period", "3 years", "SC.warranty"),
                      ("Preventive maintenance during warranty", "Included", "SC.pm_warranty")],
            "accessories": [("Medical gas supply hoses", "AW.acc.gas_hoses"),
                            ("Reusable breathing circuit set", "AW.acc.breathing_circuit"),
                            ("CO2 absorber canister", "AW.acc.absorber"),
                            ("Reusable SpO2 sensor", "PM.acc.spo2_sensor")],
            "accessory_lines": [],
            "notes": ["CO2 absorber canisters are not included in the price and are supplied at additional cost.",
                      "Delivery excludes customs clearance charges."],
        },
    },
}

DEV_EXPECTED = {
    "OT-SPEC": {
        "VENDOR-ALPHA": {"AW-001": C, "AW-002": C, "AW-003": C, "AW-004": C, "AW-005": C, "AW-006": C, "AW-007": C,
                         "AW-A01": C, "AW-A02": C, "AW-A03": C, "VT-001": C, "VT-002": C, "VT-003": C, "VT-004": C,
                         "VT-005": C, "VT-A01": C, "PM-001": C, "PM-002": C, "PM-003": C, "PM-004": C, "PM-005": C,
                         "PM-A01": C, "DOC-001": C, "DOC-002": C, "DOC-003": INS},
        "VENDOR-BRAVO": {"AW-001": NC, "AW-002": NC, "AW-003": C, "AW-004": NC, "AW-005": C, "AW-006": NC,
                         "AW-007": C, "AW-A01": C, "AW-A02": NC, "AW-A03": INS, "VT-001": C, "VT-002": NC,
                         "VT-003": C, "VT-004": NC, "VT-005": NC, "VT-A01": C, "PM-001": NC, "PM-002": INS,
                         "PM-003": C, "PM-004": C, "PM-005": C, "PM-A01": C, "DOC-001": C, "DOC-002": C, "DOC-003": C},
        "VENDOR-CHARLIE": {"AW-001": C, "AW-002": INS, "AW-003": CON, "AW-004": C, "AW-005": C, "AW-006": C,
                           "AW-007": INS, "AW-A01": INS, "AW-A02": C, "AW-A03": C, "VT-001": C, "VT-002": CON,
                           "VT-003": C, "VT-004": C, "VT-005": C, "VT-A01": INS, "PM-001": C, "PM-002": C,
                           "PM-003": NC, "PM-004": C, "PM-005": C, "PM-A01": C, "DOC-001": INS, "DOC-002": C,
                           "DOC-003": INS},
    },
    "OT-BID": {
        "VENDOR-ALPHA": {"SC-001": C, "SC-002": C, "SC-003": C, "SC-004": C, "SC-005": C,
                         "AW-A01": CON, "AW-A02": C, "AW-A03": C, "VT-A01": C, "PM-A01": C},
        "VENDOR-BRAVO": {"SC-001": CON, "SC-002": NC, "SC-003": C, "SC-004": NC, "SC-005": INS,
                         "AW-A01": C, "AW-A02": NC, "AW-A03": INS, "VT-A01": C, "PM-A01": C},
        "VENDOR-CHARLIE": {"SC-001": C, "SC-002": C, "SC-003": C, "SC-004": C, "SC-005": C,
                           "AW-A01": C, "AW-A02": C, "AW-A03": CON, "VT-A01": INS, "PM-A01": C},
    },
    "OT-INTERFACE": {
        "VENDOR-ALPHA": {"IF-GAS-PRESSURE-AW": C, "IF-GAS-PRESSURE-VT": C, "IF-GAS-O2": C, "IF-GAS-AIR": C,
                         "IF-GAS-N2O": C, "IF-GAS-AGSS": C, "IF-EL-VOLTAGE-AW": C, "IF-EL-VOLTAGE-VT": C,
                         "IF-EL-VOLTAGE-PM": C, "IF-EL-UPS-CAPACITY": C, "IF-EL-UPS-OUTLETS": CON, "IF-EL-DATA": INS},
        "VENDOR-BRAVO": {"IF-GAS-PRESSURE-AW": NC, "IF-GAS-PRESSURE-VT": C, "IF-GAS-O2": C, "IF-GAS-AIR": C,
                         "IF-GAS-N2O": C, "IF-GAS-AGSS": C, "IF-EL-VOLTAGE-AW": C, "IF-EL-VOLTAGE-VT": C,
                         "IF-EL-VOLTAGE-PM": C, "IF-EL-UPS-CAPACITY": NC, "IF-EL-UPS-OUTLETS": CON, "IF-EL-DATA": INS},
        "VENDOR-CHARLIE": {"IF-GAS-PRESSURE-AW": C, "IF-GAS-PRESSURE-VT": C, "IF-GAS-O2": C, "IF-GAS-AIR": C,
                           "IF-GAS-AGSS": C, "IF-EL-VOLTAGE-AW": C, "IF-EL-VOLTAGE-VT": C, "IF-EL-VOLTAGE-PM": C,
                           "IF-EL-UPS-REQ-PM": INS, "IF-EL-UPS-CAPACITY": INS, "IF-EL-UPS-OUTLETS": CON,
                           "IF-EL-DATA": INS},
    },
    "cross_conflicts": [["VENDOR-ALPHA", "AW.acc.gas_hoses"], ["VENDOR-CHARLIE", "AW.acc.absorber"]],
    "exclusions": {  # vendor -> list of (sentence fragment, mapped key or None)
        "VENDOR-ALPHA": [["exclude medical gas supply hoses", "AW.acc.gas_hoses"]],
        "VENDOR-BRAVO": [["Installation excludes", "SC.installation"], ["Warranty excludes", None]],
        "VENDOR-CHARLIE": [["CO2 absorber canisters are not included", "AW.acc.absorber"],
                           ["Delivery excludes customs", None]],
    },
    "unparsed_requirements": ["AW-008"],
}

DEV_INFRA = {
    "gas": {"file": "orion_medical_gas_submission.pdf", "vendor": "INFRA-MG-CONTRACTOR",
            "title": "PROJECT ORION - Medical Gas Pipeline System - Contractor Technical Submission",
            "sections": [("1. Medical gas services per operating theatre", [
                ("Pendant outlets per operating theatre", "O2 x2, AIR x2, N2O x1, VAC x2"),
                ("AGSS terminal units per operating theatre", "1")]),
                ("2. Distribution", [("Pipeline pressure at terminal units", "4.0 - 4.5 bar")])]},
    "electrical": {"file": "orion_electrical_submission.docx", "vendor": "INFRA-EL-CONTRACTOR",
                   "title": "PROJECT ORION - Electrical Services and UPS - Contractor Technical Submission",
                   "sections": [("1. Electrical supply to operating theatres", [
                       ("Nominal supply voltage", "230 V"),
                       ("UPS capacity allocated per operating theatre", "1.5 kVA"),
                       ("UPS-backed socket outlets per operating theatre", "4")]),
                       ("2. Room data sheet summary (operating theatre)", [("UPS-backed outlets", "6")])]},
}


# ============================================================================ BLIND SCENARIO
BLIND_SPEC = [
    ("1. Anaesthesia machines", [
        ("AW-101", "Maximum fresh gas flow: a minimum of 12 l/min shall be available.",
         dict(parameter_key="AW.fresh_gas_flow_max", operator="min", value=12, unit="l/min")),
        ("AW-102", "The delivered tidal volume range shall span 10 ml to 1600 ml.",
         dict(parameter_key="AW.tidal_volume", operator="covers", value=10, value_max=1600, unit="ml")),
        ("AW-103", "PEEP upper limit shall be ≥ 25 hPa.",
         dict(parameter_key="AW.peep_max", operator="min", value=25, unit="hpa")),
        ("AW-104", "Battery runtime shall be no less than 1.5 hours.",
         dict(parameter_key="AW.battery", operator="min", value=1.5, unit="hours")),
        ("AW-105", "The anaesthesia machine shall be equipped with agent gas monitoring.",
         dict(parameter_key="AW.agent_monitoring", operator="present")),
        ("AW-106", "The workstation shall offer volume guarantee in pressure modes.", None),
        ("AW-107", "Each anaesthesia machine shall be supplied with a hose set for O2, AIR and N2O.",
         dict(parameter_key="AW.acc.gas_hoses", operator="present")),
        ("AW-108", "Each workstation shall be supplied with a spare sodalime container.", None),
    ]),
    ("2. Critical care ventilators", [
        ("VT-101", "The ventilator shall provide a maximum inspiratory flow of at least 150 L/min.",
         dict(parameter_key="VT.peak_flow", operator="min", value=150, unit="l/min")),
        ("VT-102", "Main unit weight of the ventilator shall not exceed 40 kg.",
         dict(parameter_key="VT.weight", operator="max", value=40, unit="kg")),
        ("VT-103", "The ventilator shall include NIV mode.", dict(parameter_key="VT.niv", operator="present")),
        ("VT-104", "Ventilator internal battery operating time: minimum of 90 minutes.",
         dict(parameter_key="VT.battery", operator="min", value=90, unit="minutes")),
        ("VT-105", "The ventilator tidal volume range shall cover 20 mL to 2000 mL and the device shall operate "
                   "for at least 60 minutes on battery.", None),
    ]),
    ("3. Physiological monitors", [
        ("PM-101", "The screen size of the patient monitor shall be at least 19 inches.",
         dict(parameter_key="PM.display_size", operator="min", value=19, unit="inches")),
        ("PM-102", "The patient monitor shall offer capnography.", dict(parameter_key="PM.etco2", operator="present")),
        ("PM-103", "Patient monitor IBP channels: not less than 4.",
         dict(parameter_key="PM.ibp_channels", operator="min", value=4, unit="count")),
        ("PM-104", "The patient monitor shall support an HL7 interface.",
         dict(parameter_key="PM.hl7", operator="present")),
        ("PM-105", "Each patient monitor shall be supplied with an NIBP cuff set (adult and paediatric).",
         dict(parameter_key="PM.acc.nibp_cuffs", operator="present")),
    ]),
    ("4. Submittals", [
        ("DOC-101", "The bidder shall submit the service manual.",
         dict(parameter_key="DOC.service_manual", operator="submitted")),
        ("DOC-102", "The bidder shall submit a certificate of conformity.",
         dict(parameter_key="DOC.conformity", operator="submitted")),
    ]),
    ("5. Commercial requirements", [
        ("SC-101", "Installation shall be included in the tender price.",
         dict(parameter_key="SC.installation", operator="included")),
        ("SC-102", "Commissioning shall be included in the tender price.",
         dict(parameter_key="SC.commissioning", operator="included")),
        ("SC-103", "Operator training shall be included.", dict(parameter_key="SC.training", operator="included")),
        ("SC-104", "The defects liability period shall be a minimum of 36 months.",
         dict(parameter_key="SC.warranty", operator="min", value=36, unit="months")),
        ("SC-105", "Planned preventive maintenance shall be included for the warranty duration.",
         dict(parameter_key="SC.pm_warranty", operator="included")),
    ]),
]
BLIND_FREE_TEXT = "Vendors shall guarantee spare parts availability for ten years after handover."

BLIND_VENDORS: dict[str, dict[str, Any]] = {
    "VENDOR-DELTA": {
        "tech_file": "delta_datasheet.pdf", "quote_file": "delta_offer.docx",
        "models": {"AW": "D-ANA 5", "VT": "D-VENT 8", "PM": "D-MON 2"},
        "tech": {
            "AW": [("Max. fresh gas flow", "16 l/min", "AW.fresh_gas_flow_max"),
                   ("Delivered tidal volume range", "10 ml - 1600 ml", "AW.tidal_volume"),
                   ("PEEP (maximum)", "30 cmH2O", "AW.peep_max"),
                   ("Internal battery operating time", "1 h", "AW.battery"),
                   ("Anaesthetic agent monitoring", "Integrated", "AW.agent_monitoring")],
            "VT": [("Maximum inspiratory flow", "180 L/min", "VT.peak_flow"),
                   ("Main unit weight", "34 kg", "VT.weight"),
                   ("NIV mode", "Standard", "VT.niv"),
                   ("Battery operating time", "240 min", "VT.battery")],
            "PM": [("Screen size", "19 inch", "PM.display_size"),
                   ("Capnography", "Integrated", "PM.etco2"),
                   ("IBP channels", "4", "PM.ibp_channels"),
                   ("HL7 output", "Yes", "PM.hl7")],
        },
        "interface": {
            "AW": [("Pipeline gas inlets", "Oxygen, Medical air, Nitrous oxide"),
                   ("Supply pressure range", "280 - 600 kPa"), ("Input voltage", "100 - 240 V"),
                   ("Maximum power consumption", "0.6 kVA"), ("UPS supply required", "Yes"),
                   ("Scavenging connection required", "Yes")],
            "VT": [("Pipeline gas inlets", "Oxygen, Medical air"), ("Supply pressure range", "280 - 600 kPa"),
                   ("Input voltage", "100 - 240 V"), ("Maximum power consumption", "400 VA"),
                   ("UPS supply required", "Yes")],
            "PM": [("Input voltage", "100 - 240 V"), ("Maximum power consumption", "100 VA"),
                   ("UPS supply required", "Yes"), ("LAN connection required", "Yes")],
        },
        "accessories": {"AW": [("Pipeline hoses O2/AIR/N2O", "AW.acc.gas_hoses")],
                        "PM": [("NIBP cuff set, adult", "PM.acc.nibp_cuffs")]},
        "optional_accessories": {},
        "documents": [("Service manual", "Attached", "DOC.service_manual"),
                      ("Certificate of conformity", "Attached", "DOC.conformity")],
        "summary": [],
        "quote": {
            "items": [("Anaesthesia machine D-ANA 5 (synthetic)", 4, 36000),
                      ("Ventilator D-VENT 8 (synthetic)", 4, 29000), ("Monitor D-MON 2 (synthetic)", 4, 11000)],
            "scope": [("Installation", "Included", "SC.installation"), ("Commissioning", "Included", "SC.commissioning"),
                      ("Operator training", "Included", "SC.training"),
                      ("Defects liability period", "36 months", "SC.warranty"),
                      ("Planned preventive maintenance", "Included", "SC.pm_warranty")],
            "accessories": [("Hose set (O2, AIR, N2O)", "AW.acc.gas_hoses"),
                            ("NIBP cuff set (adult and paediatric)", "PM.acc.nibp_cuffs")],
            "accessory_lines": [],
            "notes": ["Paediatric NIBP cuffs are not included and will be quoted separately.",
                      "Offer valid for 90 days."],
        },
    },
    "VENDOR-ECHO": {
        "tech_file": "echo_technical_offer.docx", "quote_file": "echo_commercial_offer.pdf",
        "models": {"AW": "E-A1", "VT": "E-V1", "PM": "E-M1"},
        "tech": {
            "AW": [("Fresh gas flow, max", "20 l/min", "AW.fresh_gas_flow_max"),
                   ("Tidal volume range", "20 - 1500 mL", "AW.tidal_volume"),
                   ("Maximum PEEP", "20 hPa", "AW.peep_max"),
                   ("Battery runtime", "120 min", "AW.battery"),
                   ("Agent gas monitoring", "Optional", "AW.agent_monitoring")],
            "VT": [("Peak inspiratory flow", "120 L/min", "VT.peak_flow"),
                   ("Device weight", "45 kg", "VT.weight"),
                   ("Non-invasive ventilation", "Yes", "VT.niv"),
                   ("Battery runtime", "90 min", "VT.battery")],
            "PM": [("Display diagonal", "15 inch", "PM.display_size"),
                   ("EtCO2 monitoring", "Yes", "PM.etco2"),
                   ("Invasive blood pressure channels", "2", "PM.ibp_channels")],
        },
        "interface": {
            "AW": [("Gas supply connections", "O2, AIR, N2O"), ("Inlet pressure range", "3.5 - 5.5 bar"),
                   ("Mains voltage", "230 V"), ("Power rating", "700 VA"), ("UPS-backed supply required", "Yes"),
                   ("AGSS connection required", "Yes")],
            "VT": [("Gas supply connections", "O2, AIR"), ("Inlet pressure range", "2.7 - 6.0 bar"),
                   ("Mains voltage", "230 V"), ("Power rating", "500 VA"), ("UPS-backed supply required", "Yes")],
            "PM": [("Mains voltage", "230 V"), ("Power rating", "90 VA"), ("UPS-backed supply required", "No")],
        },
        "accessories": {"AW": [("Medical gas hoses", "AW.acc.gas_hoses")]},
        "optional_accessories": {"PM": [("NIBP cuffs", "PM.acc.nibp_cuffs")]},
        "documents": [("Service manual", "Will be submitted upon award", "DOC.service_manual")],
        "summary": [("Ventilator - device weight", "52 kg", "VT.weight")],
        "quote": {
            "items": [("Anaesthesia workstation E-A1 (synthetic)", 4, 30000),
                      ("Ventilator E-V1 (synthetic)", 4, 21000), ("Patient monitor E-M1 (synthetic)", 4, 6500)],
            "scope": [("Installation", "By others", "SC.installation"),
                      ("Commissioning", "Included", "SC.commissioning"),
                      ("Operator training", "Included", "SC.training"),
                      ("Warranty", "2 years", "SC.warranty")],
            "accessories": [("Medical gas hoses", "AW.acc.gas_hoses")],
            "accessory_lines": [("NIBP cuffs", "Optional", "PM.acc.nibp_cuffs")],
            "notes": ["Commissioning is excluding integration with third-party networks.",
                      "Freight and insurance are charged at extra cost."],
        },
    },
}

BLIND_EXPECTED = {
    "OT-SPEC": {
        "VENDOR-DELTA": {"AW-101": C, "AW-102": C, "AW-103": C, "AW-104": NC, "AW-105": C, "AW-107": C,
                         "VT-101": C, "VT-102": C, "VT-103": C, "VT-104": C, "PM-101": C, "PM-102": C,
                         "PM-103": C, "PM-104": C, "PM-105": INS, "DOC-101": C, "DOC-102": C},
        "VENDOR-ECHO": {"AW-101": C, "AW-102": NC, "AW-103": NC, "AW-104": C, "AW-105": NC, "AW-107": C,
                        "VT-101": NC, "VT-102": CON, "VT-103": C, "VT-104": C, "PM-101": NC, "PM-102": C,
                        "PM-103": NC, "PM-104": INS, "PM-105": NC, "DOC-101": INS, "DOC-102": INS},
    },
    "OT-BID": {
        "VENDOR-DELTA": {"SC-101": C, "SC-102": C, "SC-103": C, "SC-104": C, "SC-105": C, "AW-107": C,
                         "PM-105": CON},
        "VENDOR-ECHO": {"SC-101": NC, "SC-102": CON, "SC-103": C, "SC-104": NC, "SC-105": INS, "AW-107": C,
                        "PM-105": NC},
    },
    "OT-INTERFACE": {
        "VENDOR-DELTA": {"IF-GAS-PRESSURE-AW": C, "IF-GAS-PRESSURE-VT": C, "IF-GAS-O2": C, "IF-GAS-AIR": C,
                         "IF-GAS-N2O": C, "IF-GAS-AGSS": INS, "IF-EL-VOLTAGE-AW": C, "IF-EL-VOLTAGE-VT": C,
                         "IF-EL-VOLTAGE-PM": C, "IF-EL-UPS-CAPACITY": C, "IF-EL-UPS-OUTLETS": C, "IF-EL-DATA": C},
        "VENDOR-ECHO": {"IF-GAS-PRESSURE-AW": C, "IF-GAS-PRESSURE-VT": C, "IF-GAS-O2": C, "IF-GAS-AIR": C,
                        "IF-GAS-N2O": C, "IF-GAS-AGSS": INS, "IF-EL-VOLTAGE-AW": C, "IF-EL-VOLTAGE-VT": C,
                        "IF-EL-VOLTAGE-PM": C, "IF-EL-UPS-CAPACITY": C, "IF-EL-UPS-OUTLETS": C},
    },
    "cross_conflicts": [],
    "exclusions": {
        "VENDOR-DELTA": [["Paediatric NIBP cuffs are not included", "PM.acc.nibp_cuffs"]],
        "VENDOR-ECHO": [["Commissioning is excluding", "SC.commissioning"], ["Freight and insurance", None]],
    },
    "unparsed_requirements": ["AW-106", "AW-108", "VT-105", "UNID"],
}

BLIND_INFRA = {
    "gas": {"file": "orion_b_gas_services.docx", "vendor": "INFRA-MG-CONTRACTOR-B",
            "title": "PROJECT ORION PHASE B - Medical gases - services statement",
            "sections": [("1. Theatre services", [
                ("Terminal units per operating theatre", "Oxygen x2, Medical air x2, Nitrous oxide x1, Vacuum x2"),
                ("Nominal pipeline pressure", "400 kPa")])]},
    "electrical": {"file": "orion_b_electrical.pdf", "vendor": "INFRA-EL-CONTRACTOR-B",
                   "title": "PROJECT ORION PHASE B - Electrical services statement",
                   "sections": [("1. Theatre power", [("Mains supply voltage", "230 V"),
                                                      ("UPS capacity per theatre", "1.2 kVA"),
                                                      ("UPS socket outlets per theatre", "3"),
                                                      ("Data outlets per operating theatre", "2")])]},
}


# ============================================================================ writers
def _write_spec(path: Path, title: str, spec, free_text: str | None = None) -> dict:
    b = builder(path, title)
    b.para(NOTICE)
    b.para("Requirements below are identified by unique IDs. Values are synthetic test values.")
    truth = []
    for section, reqs in spec:
        b.heading(section)
        if free_text and section.startswith("4."):
            b.para(free_text, key="UNID")
        for rid, text, exp in reqs:
            b.para(f"{rid} {text}", key=rid)
            loc = b.locations[rid][0]
            truth.append({"requirement_id": rid, "parse_status": "parsed" if exp else "unparsed",
                          "page": loc["page"], **(exp or {})})
    b.save()
    return {"requirements": truth, "locations": b.locations}


def _write_tech(path: Path, vendor_id: str, v: dict) -> dict:
    b = builder(path, f"{vendor_id} (Synthetic) - Technical Submission - PROJECT ORION")
    b.para(NOTICE)
    names = {"AW": "Anaesthesia Workstation", "VT": "Ventilator", "PM": "Patient Monitor"}
    for i, cat in enumerate(["AW", "VT", "PM"], start=1):
        b.heading(f"{i}. {names[cat]} - Model {v['models'][cat]} (synthetic)")
        b.heading(f"{i}.1 Technical data", **({"level": 2} if isinstance(b, DocxBuilder) else {}))
        rows = v["tech"].get(cat, [])
        if isinstance(b, DocxBuilder):
            b.kv_table(rows)
        else:
            for label, value, key in rows:
                b.kv(label, value, key=key)
        b.heading(f"{i}.2 Interface requirements", **({"level": 2} if isinstance(b, DocxBuilder) else {}))
        for label, value in v["interface"].get(cat, []):
            b.kv(label, value)
        if v["accessories"].get(cat):
            b.heading(f"{i}.3 Standard accessories", **({"level": 2} if isinstance(b, DocxBuilder) else {}))
            for text, key in v["accessories"][cat]:
                b.bullet(text, key=key)
        if v["optional_accessories"].get(cat):
            b.heading(f"{i}.4 Optional accessories", **({"level": 2} if isinstance(b, DocxBuilder) else {}))
            for text, key in v["optional_accessories"][cat]:
                b.bullet(text, key=key)
    b.heading("4. Documents enclosed")
    for label, value, key in v["documents"]:
        b.kv(label, value, key=key)
    if v["summary"]:
        b.heading("5. Summary of key specifications")
        for label, value, key in v["summary"]:
            b.kv(label, value, key=key)
    b.save()
    return b.locations


def _write_quote(path: Path, vendor_id: str, q: dict) -> dict:
    b = builder(path, f"{vendor_id} (Synthetic) - Commercial Quotation - PROJECT ORION")
    b.para(NOTICE)
    b.para("Currency: USD (synthetic prices for demonstration only)")
    b.heading("1. Price schedule")
    rows = [["Item", "Description", "Qty", "Unit price", "Total"]]
    total = 0
    for i, (desc, qty, unit) in enumerate(q["items"], start=1):
        rows.append([str(i), desc, str(qty), f"{unit:,}", f"{qty * unit:,}"])
        total += qty * unit
    rows.append(["Total", "", "", "", f"{total:,}"])
    b.table(rows)
    b.heading("2. Scope of supply")
    for label, value, key in q["scope"]:
        b.kv(label, value, key=key)
    b.heading("3. Accessories included")
    for text, key in q["accessories"]:
        b.bullet(text, key=key)
    for label, value, key in q.get("accessory_lines", []):
        b.kv(label, value, key=key)
    b.heading("4. Terms and notes")
    for n in q["notes"]:
        b.para(n)
    b.save()
    return {"locations": b.locations, "total": total}


def _write_infra(path: Path, spec: dict) -> dict:
    b = builder(path, spec["title"])
    b.para(NOTICE)
    for heading, rows in spec["sections"]:
        b.heading(heading)
        for label, value in rows:
            b.kv(label, value)
    b.save()
    return b.locations


def generate(out_dir: Path, variant: str = "dev") -> dict:
    """Write all documents and the ground-truth file; returns the manifest."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if variant == "dev":
        spec, vendors, infra, expected, free = DEV_SPEC, DEV_VENDORS, DEV_INFRA, DEV_EXPECTED, None
        spec_file, name = "orion_technical_specification.pdf", "PROJECT ORION (synthetic)"
    elif variant == "blind":
        spec, vendors, infra, expected, free = BLIND_SPEC, BLIND_VENDORS, BLIND_INFRA, BLIND_EXPECTED, BLIND_FREE_TEXT
        spec_file, name = "orion_b_equipment_specification.docx", "PROJECT ORION - Phase B blind set (synthetic)"
    else:
        raise ValueError(variant)
    docs = []
    spec_truth = _write_spec(out_dir / spec_file, f"{name} - Technical Specification, Operating Theatre Equipment",
                             spec, free)
    docs.append({"doc_id": "SPEC-01", "filename": spec_file, "role": "specification", "vendor_id": None})
    claim_locations: dict[str, dict] = {}
    totals = {}
    for vid, v in vendors.items():
        locs = _write_tech(out_dir / v["tech_file"], vid, v)
        q = _write_quote(out_dir / v["quote_file"], vid, v["quote"])
        claim_locations[vid] = {"technical": locs, "quotation": q["locations"]}
        totals[vid] = q["total"]
        short = vid.split("-")[1][:3]
        docs.append({"doc_id": f"TECH-{short}", "filename": v["tech_file"], "role": "vendor_technical", "vendor_id": vid})
        docs.append({"doc_id": f"QUOTE-{short}", "filename": v["quote_file"], "role": "vendor_quotation", "vendor_id": vid})
    for kind, role in (("gas", "infra_gas"), ("electrical", "infra_electrical")):
        _write_infra(out_dir / infra[kind]["file"], infra[kind])
        docs.append({"doc_id": f"INFRA-{kind.upper()[:3]}", "filename": infra[kind]["file"], "role": role,
                     "vendor_id": infra[kind]["vendor"]})
    manifest = {
        "project": {"name": name, "variant": variant, "synthetic": True,
                    "description": "Synthetic hospital construction project: 6 operating theatres (dev) / 4 (blind). "
                                   "All data fictitious.", "room_config": {"AW": 1, "VT": 1, "PM": 1}},
        "documents": docs,
        "ground_truth": {"requirements": spec_truth["requirements"], "expected": expected,
                         "claim_locations": claim_locations, "quoted_totals": totals},
        "notice": NOTICE,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
