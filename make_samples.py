"""Create realistic (fictional) sample inputs: samples/sample_sap.pdf and samples/sample_tables.pdf."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).parent / "samples"
ss = getSampleStyleSheet()
H, B = ss["Heading2"], ss["BodyText"]

SAP = [
    ("title", "Statistical Analysis Plan"),
    ("p", "Protocol Number: ZVT-301"),
    ("p", "Protocol Title: A Phase 3, Randomized, Double-Blind, Placebo-Controlled Study of Zorvantril 150 mg "
          "in Adults with Moderate-to-Severe Plaque Psoriasis"),
    ("p", "Sponsor: Northwind Pharmaceuticals, Inc."),
    ("p", "Investigational Product: Zorvantril (150 mg subcutaneous, every 4 weeks)"),
    ("h", "1. Study Objectives"),
    ("p", "The primary objective is to evaluate the efficacy of Zorvantril 150 mg compared with placebo in "
          "adults with moderate-to-severe plaque psoriasis after 16 weeks of treatment. Secondary objectives "
          "are to evaluate the safety and tolerability of Zorvantril and its effect on skin clearance."),
    ("h", "2. Study Design"),
    ("p", "This is a multicenter, randomized, double-blind, placebo-controlled, parallel-group study. "
          "Approximately 120 subjects are randomized 1:1 to Zorvantril 150 mg or placebo, stratified by prior "
          "biologic use. The double-blind treatment period is 16 weeks, followed by a 4-week safety follow-up."),
    ("h", "3. Endpoints"),
    ("p", "Primary endpoint: the proportion of subjects achieving at least 75% improvement in Psoriasis Area "
          "and Severity Index (PASI 75) at Week 16."),
    ("p", "Key secondary endpoints: the proportion of subjects with a static Physician Global Assessment (sPGA) "
          "score of 0 or 1 at Week 16, and the change from baseline in PASI total score at Week 16."),
    ("h", "4. Analysis Populations"),
    ("p", "The Intent-to-Treat (ITT) population includes all randomized subjects, analyzed as randomized. "
          "The Safety population includes all randomized subjects who received at least one dose of study "
          "treatment, analyzed as treated."),
    ("h", "5. Statistical Methods"),
    ("p", "The primary analysis compares PASI 75 response rates between treatment groups in the ITT population "
          "using a Cochran-Mantel-Haenszel test stratified by prior biologic use, at a two-sided significance "
          "level of alpha = 0.05. Subjects with missing Week 16 data are counted as non-responders (non-responder "
          "imputation). The treatment difference in proportions is presented with a 95% confidence interval."),
    ("p", "The change from baseline in PASI is analyzed using an analysis of covariance (ANCOVA) model with "
          "treatment and stratification factor as fixed effects and baseline PASI as a covariate. Key secondary "
          "endpoints are tested in a fixed-sequence hierarchy to control the overall type I error rate."),
    ("h", "6. Safety Analyses"),
    ("p", "Adverse events are coded using MedDRA and summarized by system organ class and preferred term as "
          "treatment-emergent adverse events (TEAEs) by treatment group. Overall summaries include any TEAE, "
          "treatment-related TEAE, serious adverse events, adverse events leading to discontinuation and deaths."),
]

HDR = ["", "Zorvantril 150 mg\n(N=60)", "Placebo\n(N=60)", "Total\n(N=120)"]
TABLES = [
    ("Table 14.1.1 Subject Disposition (All Randomized Subjects)", HDR, [
        ["Randomized", "60 (100.0%)", "60 (100.0%)", "120 (100.0%)"],
        ["Treated", "60 (100.0%)", "60 (100.0%)", "120 (100.0%)"],
        ["Completed Week 16", "55 (91.7%)", "50 (83.3%)", "105 (87.5%)"],
        ["Discontinued", "5 (8.3%)", "10 (16.7%)", "15 (12.5%)"],
        ["  Adverse event", "2 (3.3%)", "3 (5.0%)", "5 (4.2%)"],
        ["  Lack of efficacy", "0", "4 (6.7%)", "4 (3.3%)"],
        ["  Withdrawal by subject", "2 (3.3%)", "2 (3.3%)", "4 (3.3%)"],
        ["  Other", "1 (1.7%)", "1 (1.7%)", "2 (1.7%)"],
    ]),
    ("Table 14.1.2 Demographics and Baseline Characteristics (ITT Population)", HDR, [
        ["Age (years), mean (SD)", "44.3 (12.1)", "45.8 (11.7)", "45.1 (11.9)"],
        ["Sex, n (%)", "", "", ""],
        ["  Male", "38 (63.3%)", "35 (58.3%)", "73 (60.8%)"],
        ["  Female", "22 (36.7%)", "25 (41.7%)", "47 (39.2%)"],
        ["Race, n (%)", "", "", ""],
        ["  White", "48 (80.0%)", "50 (83.3%)", "98 (81.7%)"],
        ["  Other", "12 (20.0%)", "10 (16.7%)", "22 (18.3%)"],
        ["Baseline PASI, mean (SD)", "21.4 (6.2)", "20.9 (5.8)", "21.2 (6.0)"],
    ]),
    ("Table 14.2.1 PASI 75 Response at Week 16 (ITT Population, NRI)",
     ["", "Zorvantril 150 mg\n(N=60)", "Placebo\n(N=60)", "Difference (95% CI)"], [
        ["PASI 75 responders, n (%)", "39 (65.0%)", "8 (13.3%)", "51.7% (37.4, 66.0)"],
        ["CMH p-value", "", "", "<0.0001"],
    ]),
    ("Table 14.2.2 Key Secondary Efficacy Endpoints at Week 16 (ITT Population)",
     ["", "Zorvantril 150 mg\n(N=60)", "Placebo\n(N=60)", "Difference (95% CI)"], [
        ["sPGA 0 or 1, n (%)", "36 (60.0%)", "7 (11.7%)", "48.3% (33.7, 62.9)"],
        ["  p-value", "", "", "<0.0001"],
        ["Change from baseline in PASI, LS mean (SE)", "-16.2 (0.8)", "-3.9 (0.9)", "-12.3 (-14.7, -9.9)"],
        ["  p-value", "", "", "<0.0001"],
    ]),
    ("Table 14.3.1 Overview of Treatment-Emergent Adverse Events (Safety Population)", HDR, [
        ["Any TEAE", "31 (51.7%)", "24 (40.0%)", "55 (45.8%)"],
        ["Treatment-related TEAE", "14 (23.3%)", "8 (13.3%)", "22 (18.3%)"],
        ["Serious TEAE", "1 (1.7%)", "2 (3.3%)", "3 (2.5%)"],
        ["TEAE leading to discontinuation", "2 (3.3%)", "3 (5.0%)", "5 (4.2%)"],
        ["Deaths", "0", "0", "0"],
    ]),
    ("Table 14.3.2 TEAEs Occurring in >=5% of Subjects by Preferred Term (Safety Population)", HDR, [
        ["Nasopharyngitis", "8 (13.3%)", "6 (10.0%)", "14 (11.7%)"],
        ["Headache", "6 (10.0%)", "5 (8.3%)", "11 (9.2%)"],
        ["Injection site erythema", "5 (8.3%)", "1 (1.7%)", "6 (5.0%)"],
        ["Upper respiratory tract infection", "4 (6.7%)", "3 (5.0%)", "7 (5.8%)"],
    ]),
]


def make_sap(path: Path) -> None:
    story = []
    for kind, text in SAP:
        if kind == "title":
            story += [Paragraph(text, ss["Title"]), Spacer(1, 12)]
        elif kind == "h":
            story.append(Paragraph(text, H))
        else:
            story.append(Paragraph(text, B))
    SimpleDocTemplate(str(path), pagesize=letter).build(story)


def make_tables(path: Path) -> None:
    story = []
    for i, (title, header, rows) in enumerate(TABLES):
        if i:
            story.append(PageBreak())
        story += [Paragraph(title, H), Spacer(1, 6)]
        data = [header] + rows
        tbl = Table(data, colWidths=[3.2 * inch, 1.6 * inch, 1.6 * inch, 1.8 * inch])
        tbl.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ]))
        story += [tbl, Spacer(1, 10), Paragraph("Source: ADSL/ADAE/ADEFF. Program: t_zvt301.sas", ss["Italic"])]
    SimpleDocTemplate(str(path), pagesize=landscape(letter)).build(story)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    make_sap(OUT / "sample_sap.pdf")
    make_tables(OUT / "sample_tables.pdf")
    print(f"Samples written to {OUT}")
