"""Extra deterministic checks for the compliance-audit engine (standard library only).

Everything here obeys one rule: a finding is raised only when the supplied text
settles the question.  When the text cannot settle it, the item is written to
``pending_review`` with the reason, never promoted to a problem.  Specifically:

* a numbered citation is reported as mismatched only when a numbered reference
  list was actually parsed and the citation points *inside* the list (a tail
  beyond the last parsed entry may be an extraction cut, so it stays pending);
* journal requirements are taken only from guideline text supplied with the case
  and every requirement keeps its verbatim quote and locator;
* an agent-authored finding counts as a problem only when its quote is found
  verbatim (whitespace/line-wrap tolerant) in the supplied material.
"""
from __future__ import annotations

import re
from typing import Any

import review_common as C

FINDING_TYPES = ("fact_error", "insufficient_evidence", "norm_problem", "suggestion")
FINDING_TYPE_LABELS = {"fact_error": "事实错误", "insufficient_evidence": "证据不足",
                       "norm_problem": "规范问题", "suggestion": "建议性意见"}
SEVERITY_LABELS = {"high": "高：提交前必须处理（伦理/隐私/证据有效性或目标期刊必备项）",
                   "medium": "中：应补齐的报告缺口或可核实的内部不一致",
                   "low": "低：轻微问题或建议"}
KIND_TO_TYPE = {"reporting_gap": "norm_problem", "integrity_signal": "insufficient_evidence",
                "verified_text_signal": "norm_problem", "verified_metadata_signal": "fact_error",
                "guideline_mismatch": "norm_problem", "consistency_signal": "insufficient_evidence",
                "suggestion": "suggestion", "review_signal": "insufficient_evidence",
                "agent": "insufficient_evidence"}
EXTRA_FACETS = ("funding", "trial_registration")
FACET_LABELS = {
    "text_reuse": "文本复用 / text reuse", "data_image_integrity": "数据与图像诚信 / data & image integrity",
    "authorship": "署名与贡献 / authorship", "conflicts_of_interest": "利益冲突 / conflicts of interest",
    "ethics_approval": "伦理审批 / ethics approval", "informed_consent": "知情同意 / informed consent",
    "data_availability": "数据可用性 / data availability", "code_availability": "代码可用性 / code availability",
    "duplicate_publication": "重复发表 / duplicate publication", "ai_use_disclosure": "AI 使用披露 / AI-use disclosure",
    "citation_integrity": "引用规范 / citation integrity", "privacy": "隐私与数据合规 / privacy",
    "copyright_license": "版权与许可 / copyright & licence", "journal_requirements": "投稿要求 / journal requirements",
    "funding": "基金与资助 / funding", "trial_registration": "试验注册 / trial registration",
    "agent_judgment": "Agent 语义判断 / agent judgment",
}
AGENT_FACETS = {"methods_reporting": "方法与统计报告 / methods & statistics reporting",
                "claims_logic": "论断与逻辑 / claims & logic",
                "language_format": "语言与格式 / language & format"}

# Broadened declaration vocabulary.  Each entry lists wording that reviewers
# accept as the statement being present; anything outside it is still only
# "not located", never "absent in reality".
DECLARATION_PATTERNS = {
    "authorship": r"author\s+contributions?|contributorship|CRediT|authors?'?\s+contributions?|作者贡献|贡献声明|署名贡献",
    "conflicts_of_interest": (r"conflicts?\s+of\s+interest|competing\s+interests?|conflicting\s+interests?|"
                              r"nothing\s+to\s+disclose|no\s+disclosures?\b|disclosure\s+statement|"
                              r"declared?\s+(?:no|none)\s+(?:competing|conflict)|利益冲突|竞争性利益|无利益冲突"),
    "ethics_approval": (r"ethics\s+(?:committee|approval|review|board|statement)|institutional\s+review\s+board|\bIRB\b|\bIACUC\b|"
                        r"institutional\s+animal\s+care|animal\s+(?:care|welfare|ethics)\s+committee|animal\s+ethics|animal\s+welfare\s+(?:authority|board|commission|body)|"
                        r"approved\s+by.{0,80}(?:ethics|institutional|committee|board|authority|council)|"
                        r"ethics\s+clearance|research\s+ethics|ethical\s+(?:approval|clearance)|"
                        r"伦理委员会|伦理审批|伦理审查|伦理声明|动物伦理|实验动物伦理|动物福利|批准编号|批件"),
    "informed_consent": (r"informed\s+consent|consent\s+(?:was\s+|were\s+)?(?:obtained|waived|given|declined|secured|documented)|"
                         r"(?:obtained|secured|took|sought|collected)\s+(?:written\s+|oral\s+|verbal\s+|explicit\s+|prior\s+|informed\s+|each\s+participant's\s+|participants'?|patient's?\s+)*consent|"
                         r"(?:provided|gave|signed|granted)\s+(?:their\s+|written\s+|oral\s+|verbal\s+|informed\s+|explicit\s+|prior\s+)*consent|"
                         r"consent\s+forms?|waivers?\s+of\s+(?:informed\s+)?consent|consent\s+to\s+(?:participate|publication|publish|take\s+part)|"
                         r"written\s+consent|oral\s+consent|verbal\s+consent|consent\s+procedure|consent\s+process|"
                         r"知情同意|知情同意书|同意参加|同意参与|签署.{0,6}同意|自愿参与"),
    "data_availability": (r"data\s+availability|availability\s+of\s+(?:the\s+)?(?:data|data\s+and\s+materials|data\s+and\s+code|supporting\s+data|datasets?)|"
                          r"data\s+sharing|data\s+access\s+statement|"
                          r"data\s+(?:that\s+[^.]{0,80}?\s+)?(?:are|is)\s+(?:publicly\s+|openly\s+|freely\s+|readily\s+|public\s+|also\s+)?available|"
                          r"dataset\s+(?:is\s+)?(?:publicly\s+|openly\s+|freely\s+)?available|available\s+(?:publicly|openly|freely|upon|on\s+(?:reasonable\s+)?request|from\s+the\s+corresponding\s+author|at\s+https?|in\s+the\s+supplementary|from\s+the\s+authors?|at\s+the\s+following|under\s+a\s+CC|via\s+(?:the\s+)?(?:repository|github|zenodo))|"
                          r"upon\s+(?:reasonable\s+)?request|deposited\s+in|accession\s+(?:number|no|code|ID)|"
                          r"repository|dryad|zenodo|figshare|osf\.io|\bGSE\d+|\bPRJNA\d+|\bE-MTAB-\d+|"
                          r"supplementary\s+(?:data|materials?|information)\s+(?:are\s+)?available|data\s+can\s+(?:be\s+)?(?:shared|provided|made\s+available)|"
                          r"数据可用性|数据共享|数据可(?:用|获取|公开|应要求提供|向.{0,12}索取)|应(?:合理)?要求提供|补充数据|存储库|数据集已上传|可在.{0,20}获取|数据材料"),
    "code_availability": (r"code\s+availability|availability\s+of\s+(?:the\s+)?code|source\s+code\s+(?:is|are)\s+available|"
                          r"code\s+(?:is|are)\s+(?:publicly\s+|openly\s+|freely\s+)?available|software\s+availability|"
                          r"available\s+(?:on|at|in)\s+(?:github|gitlab|zenodo|osf|bitbucket)|github\.com|gitlab\.com|bitbucket\.org|"
                          r"custom\s+(?:code|software|scripts?)\s+(?:is|are)\s+available|(?:code|software|scripts?)\s+(?:is|are)\s+(?:publicly\s+|openly\s+|freely\s+)?available|"
                          r"代码可用性|代码(?:公开|可获取|共享)|源代码|代码仓库|程序代码"),
    "ai_use_disclosure": (r"AI\s+use\s+disclosure|artificial\s+intelligence\s+disclosure|(?:use|declaration|statement)\s+of\s+(?:AI|generative\s+AI)|"
                          r"during\s+the\s+preparation.{0,120}(?:AI|artificial\s+intelligence|ChatGPT|GPT[- ]?\d|language\s+model|tool|technology)|"
                          r"(?:we\s+(?:acknowledge|declare)|the\s+authors?\s+(?:acknowledge|declare|state)).{0,60}(?:AI|artificial\s+intelligence|ChatGPT|GPT[- ]?\d|language\s+model)|"
                          r"(?:AI|ChatGPT|GPT[- ]?\d|tool|technology|language\s+model)[^.]{0,160}(?:full\s+responsibility|responsibility\s+for\s+the\s+content|reviewed\s+(?:and\s+edited\s+)?(?:the\s+)?(?:content|output|result)|verified\s+the\s+(?:output|content|accuracy)|checked\s+the\s+(?:output|content))|"
                          r"AI[- ]assisted\s+(?:technology|tool)s?\s+(?:was|were)\s+used|"
                          r"人工智能使用|生成式人工智能.{0,20}(?:使用|声明|披露)|大语言模型.{0,10}(?:辅助|使用|润色|声明)|AI\s*工具.{0,10}(?:使用|辅助)"),
    "funding": (r"\bfunding\b|financial\s+support|grant\s+(?:number|no\.?|ID)|\bgrants?\b|supported\s+by|funded\s+by|\bfunders?\b|\bsponsors?\b|"
                r"基金|资助|经费|国家自然科学基金|项目编号"),
    "trial_registration": (r"\btrial\s+registration|registered\s+(?:at|with|under|on|in)|registration\s+(?:number|no\.?|ID)|is\s+registered|"
                           r"\b(?:NCT|ISRCTN|EUCTR|ChiCTR|jRCT|UMIN|DRKS|CTRI|TCTR|KCT|ACTRN|ANZCTR|IRCT|SLCTR|PACTR|ReBec|RBR)[- ]?\w*\d|"
                           r"临床试验注册|注册号|注册中心|已注册"),
}

AI_USE_RX = (r"\bwe\s+used\s+(?:ChatGPT|GPT[- ]?\d|Claude|Copilot|Gemini|an?\s+(?:large\s+)?language\s+model|generative\s+AI|AI|AI[- ]based\s+tools?)\b|"
             r"\bAI[- ]assisted\s+(?:writing|editing|analysis|coding|translation|tool|technology)|"
             r"(?:ChatGPT|GPT[- ]?\d|Claude|Copilot|Gemini|DeepSeek|generative\s+AI|an?\s+(?:large\s+)?language\s+model)\s+(?:was|were)\s+used\s+(?:for|to|in)|"
             r"(?:was|were)\s+(?:generated|written|drafted|edited|polished|translated|improved|corrected)\s+(?:with|using|by)\s+(?:ChatGPT|GPT[- ]?\d|Claude|Copilot|Gemini|DeepSeek|an?\s+(?:large\s+)?language\s+model|generative\s+AI|AI)|"
             r"使用(?:生成式)?人工智能.{0,50}(?:撰写|润色|分析|编码|翻译)|我们使用\s*(?:ChatGPT|GPT|大语言模型)|借助.{0,6}(?:人工智能|大模型).{0,20}(?:撰写|润色|翻译|生成)")
AI_SUBJECT_RX = (r"evaluated\s+(?:ChatGPT|GPT|AI|an?\s+LLM)|(?:ChatGPT|GPT|AI).{0,40}(?:as\s+a\s+research\s+subject|diagnostic\s+answer|as\s+the\s+(?:intervention|tool\s+under\s+test))|"
                 r"benchmark(?:ed|ing)?\s+(?:of\s+)?(?:ChatGPT|GPT|AI|LLMs?)|performance\s+of\s+(?:ChatGPT|GPT|AI|LLMs?)|"
                 r"(?:研究|评估|评价|比较)(?:对象|主题)?.{0,20}(?:ChatGPT|GPT|人工智能|大语言模型)(?:的)?(?:表现|性能|能力|回答)")

HUMAN_SELF_REPORT_RX = (r"\b(?:we|this\s+study|the\s+study|we\s+therefore)\s+(?:recruited|enrolled|included|interviewed|surveyed|studied|followed|examined|randomi[sz]ed|observed|tested|questioned)\b|"
                        r"\b(?:participants?|patients?|subjects?|volunteers?|respondents?|children|adolescents|adults|women|men|infants?|mothers|fathers|caregivers|students|nurses|physicians|residents|interviewees|households?)\s+(?:were|was)\s+(?:recruited|enrolled|included|randomi[sz]ed|asked|interviewed|invited|consented|screened|eligible|selected|sampled|surveyed|scanned)\b|"
                        r"\binformed\s+consent\b|\bhuman\s+subjects?\b|\bquestionnaire\b|\bsurvey\s+(?:was|were|of)\b|\binterviews?\s+were\s+(?:conducted|held|performed|carried\s+out)\b|"
                        r"\bwritten\s+consent\b|\bconsent\s+form\b|\badmissions?\s+were\b|\belectronic\s+health\s+records?\b|\bEHR\b|\bmedical\s+records?\b|"
                        r"受试者|研究对象|纳入标准|问卷调查|访谈对象|知情同意|患者纳入|纳入\s*\d+\s*例|志愿者|住院患者|门诊患者|病历资料|临床资料")
ANIMAL_RX = (r"\b(?:mice|mouse|rats?|zebrafish|animals?|murine|dogs?|cats?|pigs?|piglets|rabbits?|monkeys?|macaques?|chickens?|hamsters?|guinea\s+pigs?|cattle|sheep|goats?|horses?|cows?|calves|turkeys?|ducks?|fish|frogs?|xenopus|c\.?\s*elegans|drosophila)\b|"
             r"小鼠|大鼠|斑马鱼|动物实验|实验动物|犬|狗|猴|猪|兔|鸡|果蝇|线虫|家兔|恒河猴")

TRIAL_SELF_RX = (r"\brandomi[sz]ed\s+(?:controlled\s+)?(?:clinical\s+)?trial|\bclinical\s+trial\b|\bthis\s+(?:randomi[sz]ed\s+)?trial\b|\bthe\s+(?:present|current)\s+trial\b|\bour\s+trial\b|"
                 r"\bthe\s+trial\s+was\s+(?:registered|approved|conducted)|\bwe\s+conducted\s+(?:a|an)\s+(?:randomi[sz]ed|prospective|multicent(?:er|re))|"
                 r"\bphase\s+(?:I{1,3}|IV|[1-4])\s+(?:trial|study|clinical\s+trial)|"
                 r"随机对照试验|临床试验|本试验")

REFERENCE_HEADING_RX = re.compile(r"(?:references?|reference\s+list|bibliography|literature\s+cited|works\s+cited|cited\s+literature|参考文献|文献目录|引文目录)\s*[.:：]?", re.I)
NUMERIC_CITE_RX = re.compile(r"\[(?P<keys>\d{1,3}(?:\s*[,;]\s*\d{1,3}|\s*[-–]\s*\d{1,3})*)\]")
MATH_CONTEXT_RX = re.compile(r"[∈≤≥<>~=^]\s*$|\b(?:in|of|at|between)\s*$", re.I)
AUTHOR_YEAR_STOPWORDS = {"figure", "table", "fig", "study", "group", "model", "method", "analysis", "results", "section",
                         "equation", "panel", "cohort", "phase", "trial", "see", "review", "data", "sample", "test",
                         "version", "item", "case", "step", "part", "chapter", "algorithm", "dataset", "supplementary",
                         "background", "objective", "purpose", "conclusion", "discussion", "introduction", "abstract"}
AUTHOR_YEAR_RX = re.compile(r"\((?P<name>[A-Z][a-z'’\-]{2,})(?:\s+(?:et\s+al\.?|and|&)\s*[A-Z][a-z'’\-]+)?,\s*(?P<year>(?:19|20)\d{2})(?P<suffix>[a-z])?(?=[;),])")
AUTHOR_YEAR_NARRATIVE_RX = re.compile(r"\b(?P<name>[A-Z][a-z'’\-]{2,})(?:\s+et\s+al\.?|\s+and\s+[A-Z][a-z'’\-]+)?\s*\((?P<year>(?:19|20)\d{2})(?P<suffix>[a-z])?\)")
DOI_RX = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>\[\]]+)", re.I)
YEAR_RX = re.compile(r"\b(1[89]\d{2}|20\d{2})[a-z]?\b")

# Norm references: category-level, with the anchor that was checked when this
# package was built (see references/norm-sources.md).  Clause text is never
# fetched at run time, so nothing here can quote a provision that does not exist.
NORM_SOURCES = {
    "ethics_approval": [{"document": "WMA Declaration of Helsinki (2024 revision)", "anchor": "Research Ethics Committees",
                         "url": "https://www.wma.net/policies-post/wma-declaration-of-helsinki/"},
                        {"document": "ICMJE Recommendations (updated January 2026)", "anchor": "IV.A.3.d Methods",
                         "url": "https://www.icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html"}],
    "informed_consent": [{"document": "WMA Declaration of Helsinki (2024 revision)", "anchor": "Free and Informed Consent",
                          "url": "https://www.wma.net/policies-post/wma-declaration-of-helsinki/"},
                         {"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.E Protection of Research Participants",
                          "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/protection-of-research-participants.html"}],
    "conflicts_of_interest": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.B.1.a Authors",
                               "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/author-responsibilities--conflicts-of-interest.html"},
                              {"document": "COPE Principles of Transparency and Best Practice in Scholarly Publishing", "anchor": "7. Conflicts of interest",
                               "url": "https://publicationethics.org/guidance/guideline/principles-transparency-and-best-practice-scholarly-publishing"}],
    "funding": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.B.2 Reporting Relationships and Activities",
                 "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/author-responsibilities--conflicts-of-interest.html"},
                {"document": "ICMJE Recommendations (updated January 2026)", "anchor": "IV.A.3.b Abstract (funding sources listed separately after the abstract)",
                 "url": "https://www.icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html"}],
    "data_availability": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "III.L.3 Data Sharing",
                           "url": "https://www.icmje.org/recommendations/browse/publishing-and-editorial-issues/clinical-trial-registration.html"},
                          {"document": "COPE Principles of Transparency and Best Practice in Scholarly Publishing", "anchor": "7. Data sharing and reproducibility",
                           "url": "https://publicationethics.org/guidance/guideline/principles-transparency-and-best-practice-scholarly-publishing"}],
    "trial_registration": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "III.L.1 Registration",
                            "url": "https://www.icmje.org/recommendations/browse/publishing-and-editorial-issues/clinical-trial-registration.html"}],
    "privacy": [{"document": "WMA Declaration of Helsinki (2024 revision)", "anchor": "Privacy and Confidentiality",
                 "url": "https://www.wma.net/policies-post/wma-declaration-of-helsinki/"},
                {"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.E Protection of Research Participants",
                 "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/protection-of-research-participants.html"}],
    "authorship": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.A.2 Who Is an Author?",
                    "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/defining-the-role-of-authors-and-contributors.html"},
                   {"document": "ICMJE Recommendations (updated January 2026)", "anchor": "II.A.3 Non-Author Contributors",
                    "url": "https://www.icmje.org/recommendations/browse/roles-and-responsibilities/defining-the-role-of-authors-and-contributors.html"}],
    "ai_use_disclosure": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "V.A Use of AI by Authors (section title; text not quoted)",
                           "url": "https://www.icmje.org/recommendations/"}],
    "citation_integrity": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "IV.A.3.g.i References",
                            "url": "https://www.icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html"}],
    "copyright_license": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "III.C Copyright",
                           "url": "https://www.icmje.org/recommendations/"},
                          {"document": "COPE Principles of Transparency and Best Practice in Scholarly Publishing", "anchor": "5. Copyright / 6. Licensing",
                           "url": "https://publicationethics.org/guidance/guideline/principles-transparency-and-best-practice-scholarly-publishing"}],
    "duplicate_publication": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "III.D Overlapping Publications",
                               "url": "https://www.icmje.org/recommendations/"}],
    "reporting_general": [{"document": "ICMJE Recommendations (updated January 2026)", "anchor": "IV.A.2 Reporting Guidelines",
                           "url": "https://www.icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html"}],
}
RULE_CATEGORY = {
    "compliance.ethics_approval_not_reported": "ethics_approval", "compliance.ethics_identifier_not_reported": "ethics_approval",
    "compliance.informed_consent_not_reported": "informed_consent", "compliance.coi_not_reported": "conflicts_of_interest",
    "compliance.data_availability_not_reported": "data_availability", "compliance.code_availability_not_reported": "data_availability",
    "compliance.ai_use_disclosure_not_reported": "ai_use_disclosure", "compliance.funding_not_reported": "funding",
    "compliance.trial_registration_not_reported": "trial_registration", "privacy.direct_identifier_exposed": "privacy",
    "compliance.author_contribution_not_mapped": "authorship", "compliance.contributor_not_in_author_list": "authorship",
    "compliance.retracted_source_used": "citation_integrity", "compliance.citation_reference_mismatch": "citation_integrity",
    "compliance.duplicate_reference_entry": "citation_integrity", "compliance.reference_numbering_gap": "citation_integrity",
    "compliance.reference_metadata_incomplete": "citation_integrity", "compliance.reference_style_inconsistent": "citation_integrity",
    "compliance.reference_metadata_mismatch": "citation_integrity",
    "copyright.reuse_permission_not_reported": "copyright_license",
    "integrity.possible_redundant_publication": "duplicate_publication",
}
RULE_TYPE = {
    "privacy.direct_identifier_exposed": "norm_problem", "compliance.retracted_source_used": "fact_error",
    "compliance.citation_reference_mismatch": "fact_error", "compliance.reference_metadata_mismatch": "fact_error",
    "compliance.duplicate_reference_entry": "norm_problem", "compliance.reference_numbering_gap": "suggestion",
    "compliance.reference_metadata_incomplete": "suggestion", "compliance.reference_style_inconsistent": "suggestion",
    "compliance.funding_not_reported": "suggestion", "compliance.trial_registration_not_reported": "norm_problem",
    "journal.reference_style_mismatch": "suggestion",
    "integrity.possible_unattributed_text_reuse": "insufficient_evidence", "integrity.possible_redundant_publication": "insufficient_evidence",
    "integrity.identical_image_reuse_undeclared": "insufficient_evidence", "copyright.reuse_permission_not_reported": "norm_problem",
}
RULE_SEVERITY = {
    "compliance.citation_reference_mismatch": "medium", "compliance.duplicate_reference_entry": "medium",
    "compliance.reference_numbering_gap": "low", "compliance.reference_metadata_incomplete": "low",
    "compliance.reference_style_inconsistent": "low", "compliance.reference_metadata_mismatch": "medium",
    "compliance.funding_not_reported": "low", "compliance.trial_registration_not_reported": "medium",
    "journal.reference_style_mismatch": "low",
}

DECLARED_STRONG_KEY_RX = re.compile(r"facet|aspect|check|criteri|requirement|dimension|focus|coverage|rubric|^items?$|points?|清单|检查|审查|评审|要点|要求|方面|条目", re.I)
DECLARED_WEAK_KEY_RX = re.compile(r"task|instruction|topic|categor|question|must|should|expect|principl|element|look|scope|review|audit|规范|范围", re.I)
DECLARED_SKIP_KEYS = {"output_contract", "case_id", "id", "name", "title", "abstract", "status", "schema_version", "materials",
                      "documents", "artifacts", "input", "inputs", "case", "references", "evidence", "images", "figures",
                      "comparison_corpus", "related_publications", "journal_requirements", "author_guidelines", "target_guidelines",
                      "manuscript", "paper", "document", "text", "manuscript_text", "paper_text", "full_text", "source_text",
                      "draft", "baseline_text", "material_evidence", "sources", "third_party", "restricted_data", "funding",
                      "authors", "author_contributions", "metadata_registry", "doi_registry", "material_text", "supplementary"}
DECLARED_EXCLUDED_KEYS = {"prompt", "instructions_text", "description", "summary", "background", "scenario", "context", "note",
                          "notes", "goal", "overview", "role", "purpose", "output", "expected_output", "task_description",
                          "guidance", "dataset", "materials_text", "paper_text", "full_text", "manuscript_text",
                          "material_text", "supplementary_text", "review_notes", "reviewer_notes", "difficulty", "language"}
FACET_KEYWORDS = {
    "text_reuse": r"plagiar|text\s+reuse|reuse\s+of\s+text|self[- ]?plagiar|similarity|抄袭|文字复用|文本复用|文字复制|重复率|查重|复用率",
    "data_image_integrity": r"fabricat|falsif|manipulat|image\s+(?:integrity|dupli|reus|manipulat|edit)|figure\s+(?:manipulat|dupli|reus|integrity|edit)|data\s+integrity|图像.{0,3}(?:篡改|伪造|复用|诚信|完整性|操纵)|图片.{0,3}(?:篡改|伪造|复用|操纵)|图像诚信|图像完整性|数据完整性|数据造假|篡改|伪造",
    "authorship": r"authorship|author\s+contributions?|contributorship|contributors?|CRediT|ghost\s+author|guest\s+author|gift\s+authorship|署名|作者(?!指南|须知|要求|投稿|手册|说明)|贡献声明",
    "conflicts_of_interest": r"conflict|competing|\bCOI\b|利益冲突|竞争性利益",
    "funding": r"\bfund(?:ing|s)?\b|grant|sponsor|基金|资助|经费|致谢|acknowledg",
    "ethics_approval": r"ethic|\bIRB\b|institutional\s+review|approv|animal\s+welfare|\bIACUC\b|伦理|审批|批件|动物福利|赫尔辛基|Helsinki",
    "informed_consent": r"consent|知情同意|同意书|同意(?:参加|参与)",
    "trial_registration": r"registration|registered|注册",
    "data_availability": r"data\s+avail|data\s+shar|availability\s+of\s+(?:the\s+)?data|repository|data\s+access|数据可用|数据共享|数据获取|数据可得|数据开放",
    "code_availability": r"code\s+avail|source\s+code|software\s+avail|code\s+shar|代码(?:可用|公开|共享|获取|开放|托管|仓库|开源)|开源代码",
    "duplicate_publication": r"duplicate|redundant|overlap|salami|prior\s+publication|republi|重复发表|重复发文|一稿多投|重叠发表|再次发表",
    "ai_use_disclosure": r"\bAI\b|A\.I\.|LLM|ChatGPT|generative|language\s+model|人工智能|大模型|AIGC|生成式",
    "citation_integrity": r"citat|reference|bibliograph|cited|retract|引用|引文|参考文献|著录|撤稿|文献",
    "privacy": r"privacy|personal\s+(?:data|information)|identif|\bPII\b|GDPR|HIPAA|de[- ]?identif|anonym|隐私|个人信息|患者信息|身份信息|敏感信息|脱敏|去标识|识别信息|泄露|匿名化",
    "copyright_license": r"copyright|licen[cs]|permission|third[- ]party|reuse\s+permission|版权|许可|授权|转载|改编|合理使用|复用条件",
    "journal_requirements": r"journal|guideline|author[_\s-]*(?:guide|instruction)|submission|template|word\s+limit|投稿|期刊|指南|字数|模板|体例|投稿须知|格式要求|排版格式|格式规范|格式冲突",
    "methods_reporting": r"method|statistic|sample\s+size|p[- ]value|confidence\s+interval|reproduc|方法|统计|样本量|置信区间|可复现|实验设计",
    "claims_logic": r"claim|logic|overclaim|overstat|argument|reasoning|conclusion|limitation|逻辑|结论(?:是否|的)?(?:支持|过度|推断)|过度(?:推断|外推|断言)|论证|推理|局限",
    "language_format": r"language|grammar|spelling|writing\s+quality|readab|terminolog|语言|语法|术语|表达|可读",
}
TASK_HEADING_RX = re.compile(r"检查(?:项|面|内容|点|清单)|审查(?:项|面|要点|范围|内容|清单)|评审(?:要点|范围|项|标准)|review\s+(?:items?|scope|aspects|facets|criteria|checklist|requirements?)|check\s*(?:list|items?|s\b)|what\s+to\s+(?:check|review)|要检查|需要检查|必须检查|逐项核查", re.I)
TASK_BULLET_RX = re.compile(r"^\s*(?:[-*•·▪◦]|\[[ xX✓✔]\]|\d{1,2}[.)、]|（\d{1,2}）|\(\d{1,2}\)|[①-⑳]|[一二三四五六七八九十]+、)\s+(.*\S)\s*$")
TASK_PROCESS_RX = re.compile(
    r"result\.json|/app/output|/app/work|/input/|output_contract|case_id|GITHUB_URL|"
    r"^\s*(?:read|save|write|produce|run|output|return|create|do\s+not|never)\b|"
    r"输出(?:格式|字段|文件|结果|为|到|至)|保存(?:到|至|为)|写入|读取(?:材料|文件|输入)|运行(?:脚本|命令|代码文件)|"
    r"不得|不要|请勿|禁止|凭空|"
    r"提供.{0,12}(?:位置|依据|证据|严重度|修改建议)|为每个问题|逐条审查输入|区分事实错误|标记待复核|"
    r"按题目检查项|字段要求|格式要求|包含.{0,10}字段|附加.{0,6}字段|提交目录|提交材料|GitHub", re.I)
ITEM_DOMAIN_RX = re.compile(
    r"ethic|consent|citat|reference|conflict|competing|plagiar|retract|privacy|identif|copyright|licen[cs]|permission|"
    r"guideline|journal|format|word\s+limit|author|funding|grant|data\s+avail|code\s+avail|\bAI\b|statistic|method|"
    r"limitation|overclaim|declaration|statement|disclos|伦理|知情|同意|引用|引文|文献|利益冲突|抄袭|重复发表|"
    r"隐私|个人信息|脱敏|版权|许可|授权|指南|期刊|投稿|格式|字数|署名|作者|基金|资助|数据可用|代码|人工智能|"
    r"统计|方法|局限|结论|检查|核查|审查|声明|规范", re.I)


def finding_type(finding: dict) -> str:
    rule = str(finding.get("rule") or "")
    if rule in RULE_TYPE:
        return RULE_TYPE[rule]
    if finding.get("finding_type") in FINDING_TYPES:
        return finding["finding_type"]
    return KIND_TO_TYPE.get(str(finding.get("kind") or ""), "insufficient_evidence")


def norm_source(category: str | None) -> dict:
    documents = NORM_SOURCES.get(category or "", NORM_SOURCES["reporting_general"])
    return {"category": category or "reporting_general", "documents": [dict(d) for d in documents],
            "status": "category-level norm reference; clause text is not fetched at run time; "
                      "the target journal's own instructions prevail where they differ"}


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# ---------------------------------------------------------------------------
# Reference list parsing and citation reconciliation
# ---------------------------------------------------------------------------

def reference_section(doc: C.Document) -> dict:
    """Locate the bibliography: spans between a reference heading and the next heading."""
    spans: list[dict] = []
    heading = None
    in_refs = False
    for span in doc.spans:
        if span["kind"] == "heading":
            text = C.normalise_space(span["text"]).strip("#:：")
            plain = re.sub(r"^\d+(?:\.\d+)*[.)、]?\s*", "", text).strip()
            if REFERENCE_HEADING_RX.fullmatch(plain):
                in_refs = True
                heading = heading or text
                continue
            if in_refs:
                in_refs = False
        elif in_refs:
            spans.append(span)
    if not spans:
        return {"found": False, "spans": [], "text": "", "heading": None, "start": None, "end": None}
    start, end = spans[0]["start"], spans[-1]["end"]
    return {"found": True, "spans": spans, "text": doc.text[start:end], "heading": heading, "start": start, "end": end}


_BRACKET_ENTRY = re.compile(r"^\[(\d{1,3})\]\s*(.*)$")
_DOTTED_ENTRY = re.compile(r"^(\d{1,3})[.)]\s+(\D.*)$")


def parse_reference_entries(block: dict, doc: C.Document) -> list[dict]:
    """Split the bibliography text into entries with their leading numbers.

    Bracketed numbers are trusted as-is.  Dotted/parenthesised numbers are
    accepted only when the resulting sequence is predominantly consecutive, so
    a wrapped line such as ``2020. Title`` cannot masquerade as entry 2020.
    """
    if not block.get("found"):
        return []
    entries: list[dict] = []
    current: dict | None = None
    offset = block["start"]
    segments: list[tuple[str, int]] = []
    for line in block["text"].split("\n"):
        # pdftotext -layout keeps two-column reference lists on one line, separated
        # by wide gaps: "1. Author ... 22-7.      2. Author ..." -> two entries.
        cuts = [0] + [m.end() for m in re.finditer(r"(?<=\S)\s{3,}(?=\d{1,3}[.)]\s+\S)|(?<=\S)\s{3,}(?=\[\d{1,3}\]\s*\S)", line)] + [len(line)]
        segments.extend((line[a:b], offset + a) for a, b in zip(cuts, cuts[1:]))
        offset += len(line) + 1
    for line, offset in segments:
        stripped = line.strip()
        if stripped:
            bracket = _BRACKET_ENTRY.match(stripped)
            dotted = _DOTTED_ENTRY.match(stripped) if not bracket else None
            match = bracket or dotted
            if match:
                current = {"number": int(match.group(1)), "marker": "bracket" if bracket else "dot", "text": match.group(2).strip(),
                           "start": offset, "page": doc.page_at(offset), "line": doc.line_at(offset)}
                entries.append(current)
            elif current is None:
                current = {"number": None, "marker": "none", "text": stripped, "start": offset,
                           "page": doc.page_at(offset), "line": doc.line_at(offset)}
                entries.append(current)
            else:
                current["text"] = (current["text"] + " " + stripped).strip()
    first_numbered = next((i for i, e in enumerate(entries) if e["number"] is not None), None)
    if first_numbered:
        entries = entries[first_numbered:]
    dotted = [e for e in entries if e["marker"] == "dot"]
    if len(dotted) >= 2:
        numbers = [e["number"] for e in dotted]
        consecutive = sum(1 for a, b in zip(numbers, numbers[1:]) if b == a + 1)
        increasing = all(b > a for a, b in zip(numbers, numbers[1:])) and numbers[0] == 1
        if consecutive < 0.6 * (len(numbers) - 1) and not increasing:
            # not a reliable numbering: keep the entries but drop the numbers
            for entry in entries:
                if entry["marker"] == "dot":
                    entry["marker"], entry["number"] = "none", None
            entries = _merge_unnumbered(entries)
    return entries


def _merge_unnumbered(entries: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for entry in entries:
        if entry["marker"] == "none" and merged and merged[-1]["marker"] == "none":
            merged[-1]["text"] = (merged[-1]["text"] + " " + entry["text"]).strip()
        else:
            merged.append(dict(entry))
    return merged


def _reference_style(entries: list[dict]) -> str:
    bracketed = sum(1 for e in entries if e["marker"] == "bracket")
    dotted = sum(1 for e in entries if e["marker"] == "dot")
    if bracketed >= 2 and bracketed >= dotted:
        return "bracket_numbered"
    if dotted >= 2:
        return "dot_numbered"
    if entries:
        return "unnumbered"
    return "none"


def _expand_keys(raw: str) -> list[int]:
    keys: list[int] = []
    for part in re.split(r"[,;]", raw):
        part = part.strip()
        if not part:
            continue
        span = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
        if span:
            low, high = int(span.group(1)), int(span.group(2))
            if high >= low and high - low <= 60:
                keys.extend(range(low, high + 1))
            continue
        if part.isdigit():
            keys.append(int(part))
    return keys


def citation_mentions(doc: C.Document, ref_offsets: set[tuple[int, int]]) -> dict:
    numeric: dict[int, list[dict]] = {}
    author_year: list[dict] = []
    for span in doc.spans:
        if span["kind"] == "heading" or (span["start"], span["end"]) in ref_offsets:
            continue
        text = span["text"]
        for match in NUMERIC_CITE_RX.finditer(text):
            before = text[max(0, match.start() - 3):match.start()]
            if MATH_CONTEXT_RX.search(before):
                continue
            for key in _expand_keys(match.group("keys")):
                if key == 0:
                    continue
                numeric.setdefault(key, []).append({"span": span, "raw": match.group(0)})
        for pattern in (AUTHOR_YEAR_RX, AUTHOR_YEAR_NARRATIVE_RX):
            for match in pattern.finditer(text):
                if match.group("name").casefold() in AUTHOR_YEAR_STOPWORDS:
                    continue
                author_year.append({"name": match.group("name"), "year": match.group("year"), "span": span, "raw": match.group(0)})
    return {"numeric": numeric, "author_year": author_year}


def _entry_locator(doc: C.Document, entry: dict) -> str:
    return f"p.{entry['page']}; references; line {entry['line']}"


def reconcile_references(doc: C.Document, registry: list[dict] | None = None) -> dict:
    """Citation/reference reconciliation with conservative finding rules."""
    out: dict = {"findings": [], "pending": [], "checks": [], "status": "not_performed"}
    block = reference_section(doc)
    entries = parse_reference_entries(block, doc)
    style = _reference_style(entries)
    mentions = citation_mentions(doc, {(s["start"], s["end"]) for s in block["spans"]} if block["found"] else set())
    numeric = mentions["numeric"]
    out["reference_list"] = {"found": block["found"], "heading": block["heading"], "style": style,
                             "entries": len(entries), "first_entry_locator": _entry_locator(doc, entries[0]) if entries else None}
    out["numeric_citations"] = {"distinct_keys": len(numeric), "total_markers": sum(len(v) for v in numeric.values()),
                                "max_key": max(numeric) if numeric else None}

    # --- metadata quality of the entries (suggestion level unless identical) ---
    seen: dict[str, dict] = {}
    for entry in entries:
        if len(entry["text"]) < 40:
            continue
        key = re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", entry["text"].casefold())
        if key in seen:
            out["findings"].append({"rule": "compliance.duplicate_reference_entry", "facet": "citation_integrity",
                                    "category": "引用规范", "kind": "verified_text_signal", "verdict": "duplicate_entry",
                                    "location": _entry_locator(doc, entry), "excerpt": entry["text"][:300],
                                    "evidence_quote": seen[key]["text"][:300], "evidence_locator": _entry_locator(doc, seen[key]),
                                    "basis": "Two reference entries have identical text after punctuation normalisation.",
                                    "fix": "Remove the duplicate entry and renumber citations, or correct the entry that was pasted twice."})
        else:
            seen[key] = entry
    without_year = [e for e in entries if not YEAR_RX.search(e["text"]) and len(e["text"]) >= 25
                    and (e["number"] is not None or style == "unnumbered")]
    if entries and without_year:
        first = without_year[0]
        out["findings"].append({"rule": "compliance.reference_metadata_incomplete", "facet": "citation_integrity",
                                "category": "引用规范", "kind": "suggestion", "verdict": "year_not_detected",
                                "location": _entry_locator(doc, first), "excerpt": first["text"][:300],
                                "basis": f"{len(without_year)} reference entr{'y' if len(without_year) == 1 else 'ies'} contain no four-digit publication year; completeness of bibliographic metadata could not be confirmed from the text.",
                                "fix": "Compare each listed entry with the publisher record and complete missing fields (year, volume, pages or DOI)."})
    if len(entries) >= 3:
        apa = sum(1 for e in entries if re.search(r"\((?:19|20)\d{2}[a-z]?\)", e["text"][:150]))
        vancouver = sum(1 for e in entries if re.search(r"\.\s*(?:19|20)\d{2};|;\s*(?:19|20)\d{2};", e["text"]))
        mixed_markers = len({e["marker"] for e in entries if e["marker"] != "none"}) > 1
        out["style_markers"] = {"apa_like": apa, "vancouver_like": vancouver, "mixed_numbering_markers": mixed_markers}
        if (apa >= 1 and vancouver >= 2) or (vancouver >= 1 and apa >= 2) or mixed_markers:
            out["findings"].append({"rule": "compliance.reference_style_inconsistent", "facet": "citation_integrity",
                                    "category": "引用规范", "kind": "suggestion", "verdict": "mixed_reference_style",
                                    "location": block["heading"] or "references", "excerpt": (block["text"][:300] if block["found"] else None),
                                    "basis": f"Reference entries mix style markers (author-year-in-parentheses: {apa}; year-after-journal: {vancouver}; mixed numbering markers: {mixed_markers}).",
                                    "fix": "Apply one reference style consistently, as required by the target journal, and re-check the list."})

    # --- numeric reconciliation ------------------------------------------------
    if style in {"bracket_numbered", "dot_numbered"}:
        numbers = sorted({e["number"] for e in entries if e["number"] is not None})
        max_entry = max(numbers) if numbers else 0
        inner_missing = sorted(k for k in numeric if k not in numbers and k <= max_entry)
        tail_missing = sorted(k for k in numeric if k > max_entry)
        for key in inner_missing:
            first = numeric[key][0]
            out["checks"].append({"citation_key": key, "reference_found": False, "citation_locator": doc.locator(first["span"]),
                                  "citation_quote": first["span"]["text"][:300], "citation_count": len(numeric[key])})
            out["findings"].append({"rule": "compliance.citation_reference_mismatch", "facet": "citation_integrity",
                                    "category": "引用规范", "kind": "verified_text_signal", "verdict": "numeric_citation_without_reference_entry",
                                    "location": doc.locator(first["span"]), "excerpt": first["span"]["text"][:600],
                                    "basis": f"Numeric citation {first['raw']} occurs {len(numeric[key])} time(s) in the body, but the numbered reference list (parsed {len(numbers)} entries, 1-{max_entry}) has no entry {key}.",
                                    "fix": f"Add reference entry {key} or correct the citation number after checking the bibliography."})
        for key in sorted(k for k in numeric if k in numbers):
            out["checks"].append({"citation_key": key, "reference_found": True, "citation_locator": doc.locator(numeric[key][0]["span"]),
                                  "citation_count": len(numeric[key])})
        if tail_missing:
            out["pending"].append("Citations " + ", ".join(f"[{k}]" for k in tail_missing[:12]) +
                                  f" exceed the last parsed reference entry ({max_entry}); the bibliography may be truncated in the supplied text or continue elsewhere. Verify against the original.")
        gaps = [k for k in range(1, max_entry + 1) if k not in numbers]
        if gaps and len(numbers) >= 3:
            out["findings"].append({"rule": "compliance.reference_numbering_gap", "facet": "citation_integrity",
                                    "category": "引用规范", "kind": "suggestion", "verdict": "numbering_gap",
                                    "location": _entry_locator(doc, entries[0]), "excerpt": f"missing numbers: {gaps[:20]}",
                                    "basis": f"The numbered reference list skips {gaps[:20]} between 1 and {max_entry}.",
                                    "fix": "Renumber the list and the in-text citations, or restore the missing entries."})
        uncited = [k for k in numbers if k not in numeric]
        for key in uncited[:20]:
            entry = next(e for e in entries if e["number"] == key)
            out["checks"].append({"citation_key": key, "reference_found": True, "citation_count": 0,
                                  "reference_locator": _entry_locator(doc, entry), "status": "not_cited_requires_human_check"})
        if uncited:
            out["pending"].append(f"{len(uncited)} reference entr{'y is' if len(uncited) == 1 else 'ies are'} never cited by number in the parsed body text ({', '.join(str(k) for k in uncited[:12])}); citations inside tables, figures or supplementary files were not visible to this check.")
        order = sorted(numeric, key=lambda k: numeric[k][0]["span"]["start"])
        out["first_citation_order_monotonic"] = order == sorted(order)
        out["status"] = "reconciled" if not inner_missing else "mismatch"
    elif entries:
        unmatched = []
        for mention in mentions["author_year"]:
            name, year = mention["name"], mention["year"]
            hit = any(re.search(r"(?<![A-Za-z])" + re.escape(name), e["text"], re.I) and year in e["text"] for e in entries)
            if not hit:
                unmatched.append(mention)
        for mention in unmatched[:15]:
            out["pending"].append(f"Author-year citation '{mention['raw']}' has no reference entry containing both the surname and the year; verify name spelling and the reference list (citation at {doc.locator(mention['span'])}).")
        out["author_year_mentions"] = len(mentions["author_year"])
        out["author_year_unmatched"] = len(unmatched)
        out["status"] = "author_year_checked" if not unmatched else "author_year_unmatched"
        if numeric:
            out["pending"].append("Numeric markers such as [n] occur in the body, but the reference list is not numbered in a parseable way; numeric reconciliation was not performed.")
    else:
        out["status"] = "reference_list_not_parsed"
        if numeric:
            out["pending"].append("Numeric citations occur in the body, but no parseable reference list was located in the supplied text; citation-reference reconciliation was not performed (the bibliography may be missing from the supplied material).")
    out["verification"] = verify_against_registry(entries, registry, doc, out)
    return out


def verify_against_registry(entries: list[dict], registry: list[dict] | None, doc: C.Document, out: dict) -> dict:
    """Offline DOI/title/retraction check against a metadata registry supplied with the case."""
    summary = {"with_doi": 0, "verified": 0, "title_mismatch": 0, "retracted": 0, "unverified": 0, "registry_supplied": bool(registry)}
    lookup: dict[str, dict] = {}
    for record in registry or []:
        if isinstance(record, dict) and record.get("doi"):
            lookup[C.normalise_doi(record["doi"])] = record
    for entry in entries:
        doi_match = DOI_RX.search(entry["text"])
        if not doi_match:
            continue
        summary["with_doi"] += 1
        doi = C.normalise_doi(doi_match.group(1))
        record = lookup.get(doi)
        if not record:
            summary["unverified"] += 1
            if registry:
                out["pending"].append(f"Reference DOI {doi} was not found in the supplied metadata registry; existence and metadata were not verified (entry at {_entry_locator(doc, entry)}).")
            continue
        if record.get("retracted"):
            summary["retracted"] += 1
            out["findings"].append({"rule": "compliance.retracted_source_used", "facet": "citation_integrity", "category": "引用规范",
                                    "severity": "high", "kind": "verified_metadata_signal", "verdict": "retracted_source_recorded",
                                    "location": _entry_locator(doc, entry), "excerpt": entry["text"][:300],
                                    "evidence_quote": str(record.get("retraction_notice") or record.get("title") or doi),
                                    "evidence_locator": str(record.get("source") or "supplied metadata registry"),
                                    "basis": str(record.get("retraction_notice") or f"The supplied registry marks {doi} retracted."),
                                    "fix": "Read the retraction notice, remove reliance on the retracted claim or explicitly discuss why it is cited as retracted."})
        registry_title = str(record.get("title") or "")
        if registry_title:
            score = C.f1(entry["text"][:250], registry_title)
            if score < 0.25:
                summary["title_mismatch"] += 1
                out["findings"].append({"rule": "compliance.reference_metadata_mismatch", "facet": "citation_integrity", "category": "引用规范",
                                        "kind": "verified_metadata_signal", "verdict": "doi_title_mismatch",
                                        "location": _entry_locator(doc, entry), "excerpt": entry["text"][:300],
                                        "evidence_quote": registry_title[:300], "evidence_locator": f"registry {record.get('source') or ''} doi:{doi}",
                                        "basis": f"The DOI in this entry resolves (in the supplied registry) to a different title (token overlap {score:.2f}).",
                                        "fix": "Verify the DOI and the reference text against the publisher record; correct whichever is wrong."})
            elif score < 0.5:
                out["pending"].append(f"Reference DOI {doi}: title wording differs from the registry (token overlap {score:.2f}); confirm that the entry and the DOI describe the same work.")
                summary["verified"] += 1
            else:
                summary["verified"] += 1
        else:
            summary["verified"] += 1
    return summary


# ---------------------------------------------------------------------------
# Declared review facets (the case's own checklist) and task.md extraction
# ---------------------------------------------------------------------------

def discover_declared_items(case: dict) -> list[dict]:
    """Collect the check items the case itself declares, with their JSON path."""
    items: list[dict] = []
    seen: set[str] = set()

    def add_text(value: str, path: str, key: Any = None) -> None:
        parts = [p.strip(" \t•-*·") for p in re.split(r"[\n;；]+", value) if p.strip(" \t•-*·")]
        if len(parts) == 1 and len(parts[0]) <= 240 and re.search(r"[,，、]", parts[0]):
            comma_parts = [p.strip() for p in re.split(r"[,，、]+", parts[0]) if p.strip()]
            if 2 <= len(comma_parts) <= 15 and all(2 <= len(p) <= 120 and map_item_to_facets(p) for p in comma_parts):
                parts = comma_parts
        kept: list[str] = []
        for part in parts:
            if len(part) < 2 or len(part) > 400 or TASK_PROCESS_RX.search(part):
                continue
            kept.append(part)
        for index, part in enumerate(kept, 1):
            if part.casefold() in seen:
                continue
            seen.add(part.casefold())
            items.append({"item_key": (key if key is not None and len(kept) == 1 else (f"{key}.{index}" if key is not None else None)),
                          "text": part, "source": path + (f"[{index}]" if len(parts) > 1 else "")})

    def add(value: Any, path: str) -> None:
        if isinstance(value, str):
            add_text(value, path)
        elif isinstance(value, list):
            for pos, entry in enumerate(value, 1):
                if isinstance(entry, str):
                    add_text(entry, f"{path}[{pos}]")
                elif isinstance(entry, dict):
                    text = next((str(entry[k]) for k in ("text", "label", "description", "question", "requirement", "check",
                                                          "item", "check_item", "item_text", "criterion", "criteria", "facet",
                                                          "aspect", "title", "name", "要点", "检查项", "内容")
                                 if isinstance(entry.get(k), str) and entry.get(k).strip()), None)
                    key = entry.get("id") if entry.get("id") is not None else entry.get("key")
                    if key is None:
                        key = entry.get("code")
                    if text is None:
                        text = str(key) if key is not None else None
                    if text:
                        add_text(text, f"{path}[{pos}]", key)
        elif isinstance(value, dict):
            for name, sub in value.items():
                if isinstance(sub, str) and len(sub.strip()) >= 4 and not re.fullmatch(r"[\w\-./]{1,3}", sub.strip()):
                    add_text(sub, f"{path}.{name}", name)
                else:
                    add_text(str(name), f"{path}.{name}", name)

    def walk(obj: Any, path: str, depth: int) -> None:
        if depth > 4:
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                if str(key) in DECLARED_SKIP_KEYS or str(key).casefold() in DECLARED_EXCLUDED_KEYS:
                    continue
                here = f"{path}.{key}" if path else str(key)
                strong = bool(DECLARED_STRONG_KEY_RX.search(str(key)))
                weak = strong or bool(DECLARED_WEAK_KEY_RX.search(str(key)))
                if isinstance(value, (list, dict)) and weak and value:
                    add(value, here)
                elif isinstance(value, str) and value.strip() and strong:
                    add_text(value, here)
                elif isinstance(value, str) and weak:
                    # a prose task sentence is not a checklist; only enumerated strings count
                    parts = [p for p in re.split(r"[\n;；]+", value) if p.strip()]
                    if len(parts) >= 2 and all(len(p.strip()) <= 400 for p in parts):
                        add_text(value, here)
                elif isinstance(value, (list, dict)):
                    walk(value, here, depth + 1)
        elif isinstance(obj, list):
            for pos, entry in enumerate(obj, 1):
                if isinstance(entry, (list, dict)):
                    walk(entry, f"{path}[{pos}]", depth + 1)

    walk(case, "", 0)
    return items


def extract_task_items(text: str) -> list[dict]:
    """Candidate check items from task.md: bullets/numbered lines, or lines under a checklist heading.

    Candidates are always labelled as extracted; the agent confirms or edits them.
    """
    items: list[dict] = []
    under_heading = False
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line.strip():
            continue
        if re.match(r"^\s*#{1,6}\s+", line):
            under_heading = bool(TASK_HEADING_RX.search(line))
            continue
        bullet = TASK_BULLET_RX.match(line)
        if bullet:
            body = bullet.group(1).strip()
            if (3 <= len(body) <= 400 and not TASK_PROCESS_RX.search(body)
                    and (under_heading or ITEM_DOMAIN_RX.search(body))):
                items.append({"item_key": None, "text": body, "source": f"task.md:L{number}", "extraction": "bullet_or_numbered_line"})
            continue
        if under_heading and not line.startswith(("```", "|")):
            body = line.strip()
            if body.startswith("**") and body.endswith("**"):
                continue
            if 3 <= len(body) <= 400 and not TASK_PROCESS_RX.search(body):
                items.append({"item_key": None, "text": body, "source": f"task.md:L{number}", "extraction": "line_under_checklist_heading"})
            continue
        labelled = re.match(r"^\s*(?:检查项|检查内容|审查要点|评审要点|Checklist|Check items?)\s*[:：]\s*(.+)$", line, re.I)
        if labelled:
            for part in re.split(r"[;；]", labelled.group(1)):
                if 3 <= len(part.strip()) <= 400:
                    items.append({"item_key": None, "text": part.strip(), "source": f"task.md:L{number}", "extraction": "labelled_line"})
    return items


def map_item_to_facets(text: str) -> list[str]:
    return [facet for facet, pattern in FACET_KEYWORDS.items() if re.search(pattern, text, re.I)]


def resolve_declared_items(items: list[dict], coverage: dict, overrides: dict[str, dict] | None = None,
                           engine_facets: set[str] | None = None) -> list[dict]:
    """Give every declared check item one of the four states, with engine evidence attached.

    A deterministic problem on an engine facet always stands.  For items that only the
    agent could judge, the agent's recorded checklist result is authoritative.
    """
    resolved: list[dict] = []
    overrides = overrides or {}
    engine_facets = engine_facets if engine_facets is not None else set(coverage)
    for index, item in enumerate(items, 1):
        facets = map_item_to_facets(item["text"])
        facets = [f for f in facets if f in coverage or f in AGENT_FACETS]
        item_id = str(item.get("item_key") or f"K{index}")
        verdicts = [str((coverage.get(f) or {}).get("verdict") or "not_checked") for f in facets if f in coverage]
        engine_findings = sorted({fid for f in facets if f in coverage for fid in (coverage[f].get("finding_ids") or [])})
        engine_problem = any(str((coverage.get(f) or {}).get("verdict")) == "problem" for f in facets if f in engine_facets)
        if engine_problem:
            status, support = "problem", "full"
            reason = "a deterministic rule reported a problem on this item"
        elif verdicts and all(v == "pass" for v in verdicts):
            status, support = "pass", "full"
            reason = "deterministic rules ran on this item and reported no problem"
        elif any(v == "pending" for v in verdicts):
            status, support = "pending", "partial"
            reason = "the supplied material does not settle this item (see pending_review)"
        elif "pass" in verdicts and "not_checked" in verdicts:
            status, support = "pending", "partial"
            reason = "partly verified by deterministic rules; the remaining part was not checked: " + "; ".join(
                sorted({str(coverage[f].get("reason") or "not checked") for f in facets if f in coverage and coverage[f].get("verdict") == "not_checked"}))
        elif verdicts:
            status, support = "not_checked", "partial"
            reason = "; ".join(sorted({str(coverage[f].get("reason") or "not checked") for f in facets if f in coverage}))
        else:
            status, support = "not_checked", "none"
            reason = "no deterministic rule maps to this item; judge it from the manuscript and record the result in manual_findings.json"
        record = {"item_id": item_id, "text": item["text"], "source": item["source"], "extraction": item.get("extraction"),
                  "mapped_facets": facets, "engine_support": support, "status": status, "reason": reason, "finding_ids": engine_findings}
        if not engine_problem and any(f in facets and f not in engine_facets for f in facets):
            # agent-judged facets: only the agent's own recorded result can make this a problem
            record["finding_ids"] = [fid for f in facets if f in engine_facets for fid in (coverage.get(f, {}).get("finding_ids") or [])]
            if status == "problem":
                record["status"], record["reason"] = "pending", "waiting for the agent's recorded result (manual_findings.json)"
        override = overrides.get(item_id) or overrides.get(item["text"].strip().casefold())
        if override:
            record["agent_result"] = override
            if override["status"] == "problem":
                record["finding_ids"] = engine_findings
            if override["status"] == "pass" and engine_problem:
                record["status"] = "problem"
                record["reason"] = "the agent marked this item as passed, but a deterministic problem finding exists; the finding stands"
            elif override["status"] == "pass" and not override.get("summary"):
                record["status"] = "pending"
                record["reason"] = "the agent marked this item as passed without an evidence note"
            else:
                record["status"] = override["status"]
                record["reason"] = override.get("summary") or reason
        resolved.append(record)
    return resolved


# ---------------------------------------------------------------------------
# Abstract figure consistency (pending only)
# ---------------------------------------------------------------------------

ABSTRACT_FIGURE_RX = re.compile(r"(?<![\w.])[-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?\s?%?|(?<![\w.])[-−]?\d+\.\d+\s?%?|(?<![\w.])[-−]?\d{2,3}\s?%")


def abstract_figure_consistency(doc: C.Document) -> dict:
    abstract = [s for s in doc.section_spans(r"abstract|摘要") if s["kind"] != "heading"]
    if not abstract:
        return {"status": "not_checked", "figures_checked": 0, "missing": [], "reason": "no abstract section detected"}
    body = " ".join(s["text"] for s in doc.spans if s["kind"] != "heading"
                    and not re.search(r"abstract|摘要|references?|参考文献|bibliography", s["section"], re.I))
    body_norm = re.sub(r"(?<=\d),(?=\d{3}\b)", "", body).replace("−", "-")
    figures, missing = [], []
    for span in abstract:
        for match in ABSTRACT_FIGURE_RX.finditer(span["text"]):
            raw = match.group(0).strip()
            value = re.sub(r"(?<=\d),(?=\d{3}\b)", "", raw).replace("−", "-")
            if re.fullmatch(r"(?:19|20)\d{2}", value):
                continue
            figures.append(raw)
            if value not in body_norm:
                missing.append({"figure": raw, "abstract_locator": doc.locator(span)})
    return {"status": "checked", "figures_checked": len(figures), "missing": missing[:15]}


# ---------------------------------------------------------------------------
# Guideline text -> checkable items
# ---------------------------------------------------------------------------

MODAL_RX = re.compile(r"\b(?:must|should|shall|required|requires?|need(?:s)?\s+to|has\s+to|include[ds]?|state|declare|provide|list|report|disclose|mention|indicate|be\s+given|are\s+expected|expected|are\s+to)\b|必须|应当|需要|要求|须|请", re.I)
LIMIT_PHRASE = r"(?:not\s+exceed|no\s+more\s+than|not\s+more\s+than|max(?:imum)?\s+of|up\s+to|limited\s+to|within|no\s+greater\s+than|no\s+longer\s+than|不超过|不得超过|最多|上限为|限制在|以内)"
ABSTRACT_LIMIT_RX = re.compile(r"(?:abstract|summary)[^.。]{0,80}?" + LIMIT_PHRASE + r"\s*(?:approximately\s*|about\s*|roughly\s*)?(?P<n>\d{2,4})\s*words|(?:a\s+)?(?P<m>\d{2,4})[-\s]word\s+(?:structured\s+)?abstract|摘要[^。]{0,40}?(?:不超过|不得超过|最多|限|以内)\s*(?P<k>\d{2,4})\s*(?:字|词)", re.I)
MANUSCRIPT_LIMIT_RX = re.compile(r"(?:(?:manuscript|main\s+text|article|paper|text|body|review|submission|document)[^.。]{0,60}?" + LIMIT_PHRASE + r"\s*(?:approximately\s*)?(?P<n>\d{3,6})\s*words)|(?:(?P<q>\d{3,6})[-\s]word\s+(?:limit|manuscript|article|paper|text))|(?:全文|正文|稿件)[^。]{0,30}?(?:不超过|不得超过|最多|限|以内)\s*(?P<z>\d{3,6})\s*(?:字|词)", re.I)
FIGURE_LIMIT_RX = re.compile(LIMIT_PHRASE + r"\s*(?P<n>\d+)\s*(?:figures?|illustrations?|images?|schemes?|graphs?|plots?|display\s+items)", re.I)
TABLE_LIMIT_RX = re.compile(LIMIT_PHRASE + r"\s*(?P<n>\d+)\s*(?:tables?)\b", re.I)
REFERENCE_LIMIT_RX = re.compile(LIMIT_PHRASE + r"\s*(?P<n>\d+)\s*(?:references?|citations?|bibliographic\s+entries)", re.I)
KEYWORD_LIMIT_RX = re.compile(LIMIT_PHRASE + r"\s*(?P<n>\d+)(?:\s*(?:to|-|–)\s*\d+)?\s*key\s?words", re.I)
SECTION_VOCABULARY = ("abstract", "introduction", "background", "methods", "materials and methods", "results", "discussion",
                      "conclusions", "conclusion", "limitations", "acknowledgements", "acknowledgments", "references",
                      "keywords", "highlights", "funding", "ethics", "data availability")
STRUCTURED_LABELS = ("background", "objective", "objectives", "aim", "aims", "design", "setting", "participants", "patients",
                     "methods", "materials and methods", "results", "conclusions", "conclusion", "main outcomes", "measures", "significance")
DECLARATION_KEYWORDS = {
    "conflicts_of_interest": r"conflicts?\s+of\s+interest|competing\s+interests?|利益冲突|竞争性利益",
    "funding": r"\bfunding\b|financial\s+support|\bgrants?\b|基金|资助",
    "ethics_approval": r"ethics\s+(?:approval|committee|review|clearance)|institutional\s+review\s+board|\bIRB\b|animal\s+(?:ethics|welfare|care)|伦理(?:审批|审查|委员会)",
    "informed_consent": r"informed\s+consent|consent\s+(?:to\s+participate|from\s+participants?)|知情同意",
    "data_availability": r"data\s+availability|data\s+sharing|availability\s+of\s+(?:the\s+)?data|data\s+access|数据可用性|数据共享",
    "code_availability": r"code\s+availability|availability\s+of\s+(?:the\s+)?(?:code|software)|代码可用性",
    "authorship": r"author\s+contributions?|CRediT|contributorship|作者贡献",
    "ai_use_disclosure": r"\bAI\b|artificial\s+intelligence|generative\s+AI|large\s+language\s+model|\bLLM\b|ChatGPT|人工智能",
    # trial registration is handled by its own item kind (applicable only to trials)
}
REFERENCE_STYLE_RX = re.compile(r"\b(APA|Vancouver|IEEE|Chicago|Harvard|MLA|AMA|NLM|Nature|Elsevier|numbered|author[- ]year|author–date|GB/T\s*7714)\b[^.;。]{0,40}?(?:style|format|edition|格式|体例)", re.I)
REPORTING_CHECKLIST_RX = re.compile(r"\b(PRISMA|STROBE|CONSORT|ARRIVE|STARD|SQUIRE|COREQ|CHEERS|TRIPOD|GROOMS|MIAME|CARE|SPIRIT|SAMPL|STREGA|RIGHT|PRISMA-DTA|PRISMA-P)\b[^.。]{0,80}?(?:checklist|statement|guideline|flow\s+diagram|清单|声明)", re.I)
NOT_CHECKABLE_RX = re.compile(r"line\s+number|page\s+number|double[- ]spac|font|blinded|anonymi[sz]ed|cover\s+letter|highlights|graphical\s+abstract|title\s+page|separate\s+(?:file|page)|supplementary\s+files?|ORCID|行号|页码|双倍行距|字体|盲审|匿名|投稿信|单独文件|标题页", re.I)


def parse_guideline_items(gdoc: C.Document) -> list[dict]:
    """Turn guideline prose into checkable items; each item keeps its verbatim quote and locator."""
    items: list[dict] = []

    def add(kind: str, span: dict, **fields: Any) -> None:
        record = {"kind": kind, "quote": span["text"][:500], "locator": gdoc.locator(span)}
        record.update(fields)
        items.append(record)

    for span in gdoc.spans:
        if span["kind"] == "heading":
            continue
        text = span["text"]
        for match in ABSTRACT_LIMIT_RX.finditer(text):
            value = match.group("n") or match.group("m") or match.group("k")
            if value and not re.search(r"manuscript|main\s+text|article|paper|body|全文|正文|稿件", match.group(0), re.I):
                add("abstract_word_limit", span, limit=int(value), scope="abstract")
        for match in MANUSCRIPT_LIMIT_RX.finditer(text):
            if re.search(r"abstract|summary|摘要", text[max(0, match.start() - 60):match.end()], re.I):
                continue
            value = match.group("n") or match.group("q") or match.group("z")
            if value:
                tail = text[match.end():match.end() + 80]
                includes = re.search(r"includ(?:ing|es)?\s+([^.;。]{0,80})", tail, re.I)
                add("word_limit", span, limit=int(value), scope="manuscript", counting_note=(includes.group(1).strip() if includes else None))
        for match in FIGURE_LIMIT_RX.finditer(text):
            add("figure_limit", span, limit=int(match.group("n")))
        for match in TABLE_LIMIT_RX.finditer(text):
            add("table_limit", span, limit=int(match.group("n")))
        for match in REFERENCE_LIMIT_RX.finditer(text):
            add("reference_limit", span, limit=int(match.group("n")))
        for match in KEYWORD_LIMIT_RX.finditer(text):
            add("keyword_limit", span, limit=int(match.group("n")))
        for sentence in re.split(r"(?<=[.;。；])\s+", text):
            if len(sentence) < 8:
                continue
            if MODAL_RX.search(sentence):
                for facet, pattern in DECLARATION_KEYWORDS.items():
                    if re.search(pattern, sentence, re.I):
                        add("required_declaration", span, facet=facet, sentence=sentence[:300])
                if re.search(r"structured\s+abstract", sentence, re.I):
                    labels = [label for label in STRUCTURED_LABELS if re.search(r"\b" + re.escape(label) + r"\b", sentence, re.I)]
                    add("structured_abstract", span, labels=labels)
                if re.search(r"register", sentence, re.I) and re.search(r"trial", sentence, re.I):
                    add("trial_registration_required", span, sentence=sentence[:300])
                if NOT_CHECKABLE_RX.search(sentence):
                    add("not_checkable_from_text", span, reason="the requirement concerns the rendered file or the submission system, not the extracted text", sentence=sentence[:300])
            if re.search(r"\bsections?\b|organiz|divided|章节", sentence, re.I) and not re.search(r"structured\s+abstract", sentence, re.I):
                names = [name for name in SECTION_VOCABULARY if re.search(r"\b" + re.escape(name) + r"s?\b", sentence, re.I)]
                if len(names) >= 2 or (names and MODAL_RX.search(sentence)):
                    for name in names:
                        add("required_section", span, section=name, sentence=sentence[:300])
            style = REFERENCE_STYLE_RX.search(sentence)
            if style:
                add("reference_style", span, style=style.group(1), sentence=sentence[:300])
            checklist = REPORTING_CHECKLIST_RX.search(sentence)
            if checklist:
                add("reporting_checklist", span, acronym=checklist.group(1), sentence=sentence[:300])
    merged: dict[tuple, dict] = {}
    for item in items:
        key = (item["kind"], item.get("facet"), item.get("section"), item.get("limit"), item.get("acronym"), item.get("style"))
        if key in merged:
            if item["quote"] not in merged[key]["quotes"]:
                merged[key]["quotes"].append(item["quote"])
                merged[key]["locators"].append(item["locator"])
        else:
            item["quotes"] = [item["quote"]]
            item["locators"] = [item["locator"]]
            merged[key] = item
    return list(merged.values())


def _count_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*|[\u3400-\u9fff]", text))


def check_guideline_items(items: list[dict], doc: C.Document, declarations: dict, registration_reported: bool,
                          provenance: dict, entry_count: int | None, trial_described: bool = False,
                          style_markers: dict | None = None) -> tuple[list[dict], list[dict], list[str]]:
    findings, checks, pending = [], [], []
    heading_texts = [C.normalise_space(s["text"]).strip("#:：").casefold() for s in doc.spans if s["kind"] == "heading"]
    body_spans = [s for s in doc.spans if s["kind"] != "heading"]
    abstract_text = " ".join(s["text"] for s in doc.section_spans(r"abstract|摘要") if s["kind"] != "heading")
    non_reference = [s for s in body_spans if not re.search(r"references?|bibliography|参考文献|文献", s["section"], re.I)]
    counts = {"all_text": _count_words(" ".join(s["text"] for s in body_spans)),
              "excluding_references": _count_words(" ".join(s["text"] for s in non_reference)),
              "excluding_abstract_and_references": _count_words(" ".join(s["text"] for s in non_reference if not re.search(r"abstract|摘要", s["section"], re.I))),
              "abstract": _count_words(abstract_text)}
    for item in items:
        record = {"kind": item["kind"], "status": "pending_review", "observed": None, "limit": item.get("limit"),
                  "guideline_quote": item["quote"], "guideline_locator": item["locator"], "guideline": provenance}
        kind = item["kind"]
        if kind == "abstract_word_limit":
            record["observed"] = counts["abstract"] if abstract_text else None
            if not abstract_text:
                record["note"] = "no abstract section detected in the manuscript"
            elif counts["abstract"] > item["limit"]:
                record["status"] = "exceeded"
                findings.append(_guideline_finding("journal.abstract_word_limit_exceeded", doc, record,
                                                   f"Abstract has {counts['abstract']} words against the supplied guideline limit of {item['limit']} words.",
                                                   "Shorten the abstract to the guideline limit or confirm whether the limit counts structured-abstract labels."))
            else:
                record["status"] = "within_limit"
        elif kind == "word_limit":
            lo, hi = counts["excluding_abstract_and_references"], counts["all_text"]
            record["observed"] = {"excluding_abstract_and_references": lo, "excluding_references": counts["excluding_references"], "all_text": hi}
            if lo > item["limit"]:
                record["status"] = "exceeded"
                findings.append(_guideline_finding("journal.word_limit_exceeded", doc, record,
                                                   f"Every plausible word count (from {lo} to {hi}, depending on what is included) exceeds the supplied guideline limit of {item['limit']} words.",
                                                   "Trim the manuscript to the limit or confirm with the editor which elements count."))
            elif hi <= item["limit"]:
                record["status"] = "within_limit"
            else:
                record["note"] = "compliance depends on the counting convention (references/abstract included or not)"
                pending.append(f"Word limit {item['limit']}: counted text ranges from {lo} to {hi} words depending on what is included; the guideline quote does not settle the convention.")
        elif kind in {"figure_limit", "table_limit"}:
            label = r"Fig(?:ure)?s?\.?\s*(\d+)|图\s*(\d+)" if kind == "figure_limit" else r"Tables?\s*(\d+)|表\s*(\d+)"
            numbers = [int(m.group(1)) for s in body_spans for m in re.finditer(label, s["text"], re.I)]
            record["observed"] = max(numbers) if numbers else 0
            if record["observed"] > item["limit"]:
                record["status"] = "exceeded"
                findings.append(_guideline_finding("journal.limit_exceeded", doc, record,
                                                   f"{kind.replace('_', ' ').capitalize()} {record['observed']} exceeds the supplied guideline limit of {item['limit']}.",
                                                   f"Reduce the number of {kind.split('_')[0]}s or move the remainder to supplementary material."))
            else:
                record["status"] = "within_limit"
        elif kind == "reference_limit":
            record["observed"] = entry_count
            if entry_count and entry_count > item["limit"]:
                record["status"] = "exceeded"
                findings.append(_guideline_finding("journal.limit_exceeded", doc, record,
                                                   f"Reference list has {entry_count} entries against the supplied guideline limit of {item['limit']}.",
                                                   "Reduce the number of references to the guideline limit."))
            elif entry_count:
                record["status"] = "within_limit"
            else:
                record["note"] = "reference list not parsed"
        elif kind == "keyword_limit":
            keywords = [s for s in doc.section_spans(r"keyword|关键词|index\s+terms") if s["kind"] != "heading"]
            count = len([k for k in re.split(r"[,;，；]", " ".join(s["text"] for s in keywords)) if k.strip()]) if keywords else 0
            record["observed"] = count or None
            if count > item["limit"]:
                record["status"] = "exceeded"
                findings.append(_guideline_finding("journal.limit_exceeded", doc, record,
                                                   f"{count} keywords against the supplied guideline limit of {item['limit']}.", "Reduce the number of keywords."))
            elif count:
                record["status"] = "within_limit"
            else:
                record["note"] = "no keywords section detected"
        elif kind in {"required_declaration", "trial_registration_required"}:
            facet = "trial_registration" if kind == "trial_registration_required" else item["facet"]
            reported = registration_reported if facet == "trial_registration" else declarations.get(facet, {}).get("reported", False)
            record["facet"], record["observed"] = facet, reported
            if kind == "trial_registration_required" and not trial_described and not reported:
                # a registration rule binds trials; it says nothing about a non-trial manuscript
                record["status"] = "not_applicable"
                record["note"] = "the manuscript does not describe itself as a clinical/randomised trial"
            else:
                record["status"] = "present" if reported else "missing"
                if not reported:
                    findings.append(_guideline_finding("journal.required_declaration_missing", doc, record,
                                                       f"The supplied guideline explicitly requires a {facet.replace('_', ' ')} declaration (quote: \"{(item.get('sentence') or item['quote'])[:160]}\"); no such statement was located in the manuscript.",
                                                       f"Add an honest {facet.replace('_', ' ')} statement, including a not-applicable statement where the guideline allows it."))
        elif kind == "required_section":
            name = item["section"]
            found = any(re.search(r"\b" + re.escape(name) + r"s?\b", text) for text in heading_texts)
            record["section"], record["observed"] = name, found
            record["status"] = "present" if found else "missing"
            if not found:
                findings.append(_guideline_finding("journal.required_section_missing", doc, record,
                                                   f"A section named '{name}' is required by the supplied guideline but was not found among the manuscript headings.",
                                                   f"Add a clearly labelled '{name}' section or document an applicable guideline exception."))
        elif kind == "structured_abstract":
            labels = [label for label in (item.get("labels") or STRUCTURED_LABELS) if re.search(r"\b" + re.escape(label) + r"\b", abstract_text, re.I)]
            record["observed"] = labels
            if not abstract_text:
                record["note"] = "no abstract section detected"
            elif labels:
                record["status"] = "present"
            else:
                record["status"] = "missing"
                findings.append(_guideline_finding("journal.structured_abstract_not_labelled", doc, record,
                                                   "The guideline requires a structured abstract, but none of its section labels (e.g. " + ", ".join((item.get("labels") or STRUCTURED_LABELS)[:5]) + ") was found in the abstract.",
                                                   "Label the abstract sections as the guideline requires."))
        elif kind == "reference_style":
            markers = style_markers or {}
            apa_like, vancouver_like = int(markers.get("apa_like") or 0), int(markers.get("vancouver_like") or 0)
            record["observed"] = {"author_year_like_entries": apa_like, "numbered_or_vancouver_like_entries": vancouver_like}
            wanted_author_year = bool(re.search(r"APA|Harvard|Chicago|MLA|author[- ]year|author–date|GB/T", item["style"], re.I))
            wanted_numbered = bool(re.search(r"Vancouver|IEEE|AMA|NLM|Nature|Elsevier|numbered", item["style"], re.I))
            if wanted_author_year and apa_like == 0 and vancouver_like >= 2:
                record["status"] = "mismatch"
                findings.append(_guideline_finding("journal.reference_style_mismatch", doc, record,
                                                   f"The guideline requires {item['style']} style, but none of the {vancouver_like} detectable entries carries an author-year marker; {vancouver_like} carry a Vancouver/numbered marker.",
                                                   "Reformat the reference list to the required style and re-check every entry against the publisher record.", severity="low"))
            elif wanted_numbered and vancouver_like == 0 and apa_like >= 2:
                record["status"] = "mismatch"
                findings.append(_guideline_finding("journal.reference_style_mismatch", doc, record,
                                                   f"The guideline requires {item['style']} style, but none of the {apa_like} detectable entries carries a numbered/Vancouver marker; {apa_like} carry an author-year marker.",
                                                   "Reformat the reference list to the required style and re-check every entry against the publisher record.", severity="low"))
            else:
                record["status"] = "pending_review"
                pending.append(f"Reference style '{item['style']}' is required by the guideline (quote: \"{(item.get('sentence') or item['quote'])[:120]}\"); verify the formatted list against that style manually.")
        elif kind == "reporting_checklist":
            acronym = item["acronym"]
            mentioned = any(acronym.casefold() in s["text"].casefold() for s in non_reference)
            record["observed"] = mentioned
            if not mentioned:
                pending.append(f"Reporting guideline {acronym} is required by the guideline, but the manuscript text never mentions it; the completed checklist is often a separate submission file, so this needs a human check.")
        elif kind == "not_checkable_from_text":
            record["status"] = "not_checked"
            record["note"] = item["reason"]
        checks.append(record)
    return findings, checks, pending


def _guideline_finding(rule: str, doc: C.Document, record: dict, basis: str, fix: str, severity: str = "medium") -> dict:
    provenance = record.get("guideline") or {}
    return {"rule": rule, "facet": "journal_requirements", "category": "投稿要求", "severity": severity,
            "kind": "guideline_mismatch", "verdict": "verified_requirement_mismatch",
            "location": doc.locator(doc.spans[0]) if doc.spans else "whole manuscript",
            "excerpt": (f"observed {record.get('observed')}; limit {record.get('limit')}" if record.get("limit") is not None else f"observed: {record.get('observed')}"),
            "guideline_quote": record.get("guideline_quote"), "guideline_locator": record.get("guideline_locator"),
            "required_facet": record.get("facet"), "observed": record.get("observed"),
            "evidence_quote": record.get("guideline_quote"), "evidence_locator": record.get("guideline_locator"),
            "basis": basis, "fix": fix,
            "guideline": {"version": provenance.get("version"), "locator": provenance.get("locator"), "quote": record.get("guideline_quote")},
            "basis_source": {"category": "journal_requirements",
                             "documents": [{"document": "Target author guidelines supplied with the case",
                                            "anchor": record.get("guideline_quote"), "version": provenance.get("version")}],
                             "status": "quoted from the supplied guideline text; no external clause was invented"}}


def guideline_provenance(case: dict, gdoc: C.Document | None) -> dict:
    structured = case.get("journal_requirements") or case.get("author_guidelines") or case.get("target_guidelines")
    version = locator = None
    records = [structured] if isinstance(structured, dict) else (structured if isinstance(structured, list) else [])
    for record in records:
        if isinstance(record, dict) and (record.get("version") or record.get("date")):
            version, locator = record.get("version") or record.get("date"), record.get("url") or record.get("locator") or record.get("source")
            break
    if gdoc is not None:
        locator = locator or gdoc.name
        if not version:
            match = re.search(r"(?:version|v\.?|revised|updated|effective)[^\n]{0,40}?\b(\d{4}(?:[-/.]\d{1,2}){0,2}|\d+\.\d+)\b", gdoc.text[:4000], re.I)
            version = match.group(0).strip()[:80] if match else None
    return {"version": version, "locator": locator, "source": "supplied guideline text" if gdoc is not None else "structured journal_requirements"}


# ---------------------------------------------------------------------------
# Manual (agent-authored) findings: validation against the supplied text
# ---------------------------------------------------------------------------

def validate_manual(manual: Any, doc: C.Document, extra_docs: dict[str, C.Document]) -> dict:
    """Validate agent-authored findings; keep everything, downgrade what is unverifiable."""
    report = {"findings_added": 0, "quote_verified": 0, "quote_not_found": [], "downgraded": [], "warnings": [],
              "checklist_overrides": 0, "not_checked_added": 0, "limits_added": 0}
    out = {"findings": [], "overrides": {}, "not_checked": [], "limits": [], "report": report}
    if manual is None:
        report["status"] = "no_manual_file"
        return out
    if not isinstance(manual, dict):
        report["status"], report["warnings"] = "manual_file_not_object", ["manual findings file is not a JSON object; it was ignored"]
        return out

    def list_field(key: str) -> list:
        value = manual.get(key)
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            report["warnings"].append(f"{key} was a JSON object; its values were used as a list")
            return list(value.values())
        report["warnings"].append(f"{key} has type {type(value).__name__}, expected list; it was ignored")
        return []

    for pos, raw in enumerate(list_field("findings"), 1):
        if not isinstance(raw, dict):
            report["warnings"].append(f"findings[{pos}] is not an object and was ignored")
            continue
        item = dict(raw)
        problems: list[str] = []
        ftype = item.get("finding_type") or item.get("type") or item.get("kind")
        if ftype not in FINDING_TYPES:
            if ftype:
                problems.append(f"finding_type '{ftype}' is not one of {', '.join(FINDING_TYPES)}; recorded as insufficient_evidence")
            ftype = "insufficient_evidence"
        severity = str(item.get("severity") or "medium").lower()
        if severity not in SEVERITY_LABELS:
            problems.append(f"severity '{severity}' is not high/medium/low; recorded as medium")
            severity = "medium"
        quote = item.get("quote") or item.get("excerpt") or ""
        source_name = str(item.get("source") or "")
        target = extra_docs.get(source_name) if source_name in extra_docs else doc
        located, how = target.locate_fuzzy(quote, str(item.get("location") or item.get("section") or "")) if isinstance(quote, str) else (None, "empty")
        too_short = isinstance(quote, str) and quote.strip() and (len(quote.strip()) < 20 and len(re.findall(r"\w+", quote)) < 4)
        if too_short:
            # a few characters can be found anywhere; they cannot verify anything
            located, how = None, "not_found"
        if not isinstance(quote, str) or not quote.strip():
            problems.append("no quote supplied")
        elif how == "not_found":
            problems.append("quote is too short to verify (fewer than 20 characters or 4 words)" if too_short else
                            "quote was not found verbatim (whitespace/line-wrap tolerant) in the supplied material; kept as a pending item, not a problem")
        basis, suggestion = _norm(item.get("basis")), _norm(item.get("suggestion") or item.get("fix"))
        if not basis:
            problems.append("no basis supplied")
        if not suggestion:
            problems.append("no suggestion supplied")
        unverified = any(p.startswith(("quote was not found", "quote is too short", "no quote supplied", "no basis", "no suggestion")) for p in problems)
        if unverified:
            # an unverifiable entry can neither be a problem nor high-severity: it waits for a human
            if ftype in ("fact_error", "norm_problem"):
                report["downgraded"].append(str(item.get("rule") or f"findings[{pos}]"))
                ftype = "insufficient_evidence"
            if severity != "low":
                problems.append(f"severity lowered from '{severity}' to low because the entry could not be verified")
                severity = "low"
        facet = item.get("facet")
        facet = facet if isinstance(facet, str) and (facet in FACET_LABELS or facet in AGENT_FACETS) else "agent_judgment"
        locator = (f"p.{located['page']}; {located['section']}; lines {located['line_start']}-{located['line_end']}" if located else None)
        given_loc = item.get("location") if isinstance(item.get("location"), (str, int, float)) else ""
        location = " | ".join(str(x) for x in (given_loc, locator) if x) or None
        basis_documents = item.get("basis_documents")
        basis_documents = [d for d in basis_documents if isinstance(d, dict)] if isinstance(basis_documents, list) else []
        category = item.get("category") if isinstance(item.get("category"), str) and item.get("category") else FACET_LABELS.get(facet, "Agent 判断")
        finding = {"rule": str(item.get("rule") or "agent.finding"), "facet": facet,
                   "category": category,
                   "finding_type": ftype, "severity": severity, "kind": "agent", "verdict": "agent_judged",
                   "location": location, "excerpt": (located["text"] if located else (quote if isinstance(quote, str) else None)),
                   "quote_verified": bool(located), "quote_match": how,
                   "basis": basis or "No basis was supplied by the reviewing agent; this entry needs one before it can count as a finding.",
                   "fix": suggestion or "No revision suggestion was supplied; add the concrete change the author should make.",
                   "basis_source": {"category": "agent_judgment", "documents": basis_documents,
                                    "status": ("agent-authored basis; the quoted text was verified against the supplied material" if located
                                               else "agent-authored basis; quote not verified")},
                   "source": "agent", "validation": problems}
        if not located and isinstance(quote, str) and quote:
            finding["claimed_quote"] = quote
        out["findings"].append(finding)
        report["findings_added"] += 1
        if located:
            report["quote_verified"] += 1
        else:
            report["quote_not_found"].append(str(item.get("rule") or f"findings[{pos}]"))
    for pos, raw in enumerate(list_field("checklist_results"), 1):
        if not (isinstance(raw, dict) and (raw.get("item_id") or raw.get("text"))):
            continue
        key = str(raw.get("item_id") or raw.get("text")).strip()
        summary = _norm(raw.get("summary") or raw.get("note"))
        quote = raw.get("quote")
        verified = None
        if isinstance(quote, str) and quote.strip():
            located, _how = doc.locate_fuzzy(quote)
            verified = located is not None
            if not verified:
                report["warnings"].append(f"checklist_results[{pos}] quote was not found in the manuscript; the override was ignored")
                continue
        status = raw.get("status")
        if status not in {"pass", "problem", "pending", "not_checked"}:
            report["warnings"].append(f"checklist_results[{pos}] status '{status}' is not pass/problem/pending/not_checked; ignored")
            continue
        out["overrides"][key] = {"status": status, "summary": summary, "quote": quote if verified else None, "quote_verified": verified}
        out["overrides"][key.casefold()] = out["overrides"][key]
        report["checklist_overrides"] += 1
    for raw in list_field("not_checked"):
        if isinstance(raw, dict) and _norm(raw.get("item")):
            out["not_checked"].append(f"{_norm(raw['item'])}: {_norm(raw.get('reason'))}")
        elif isinstance(raw, str) and raw.strip():
            out["not_checked"].append(raw.strip())
    report["not_checked_added"] = len(out["not_checked"])
    out["limits"] = [x.strip() for x in list_field("limits") if isinstance(x, str) and x.strip()]
    report["limits_added"] = len(out["limits"])
    report["status"] = "merged"
    return out


# ---------------------------------------------------------------------------
# Output contract: field-name heuristics
# ---------------------------------------------------------------------------

CONTRACT_HEURISTICS = (
    (r"coverage|matrix|checklist|facet|覆盖|检查项|清单", "coverage"),
    (r"uncertain|pending|review_items|human_review|待复核|不确定", "uncertainty"),
    (r"limitation|^limits$|boundary|boundaries|边界|限制", "limits"),
    (r"evidence|basis|support|依据|证据|佐证", "evidence_bounds"),
    (r"citation|reference|引用|引文|参考文献", "citation_report"),
    (r"ethic|consent|伦理|同意", "ethics_report"),
    (r"declarat|statement|声明", "declarations"),
    (r"severity|counts|严重度|统计", "severity_report"),
    (r"fix|revision|suggestion|advice|recommend|修改|建议", "revision_report"),
    (r"source|material|input|来源|材料", "sources"),
    (r"change|provenance|method|step|log|记录|方法|过程", "change_records"),
    (r"summary|overview|概要|总览", "summary"),
    (r"status|state|verdict|结果状态|状态|结论", "result_state"),
    (r"report|finding|issue|problem|violat|noncompl|non[- ]compl|audit|缺陷|问题清单|审查报告|报告", "audit_report"),
)


def heuristic_contract_values(result: dict) -> dict:
    """Derived values for unknown output_contract field names, keyed by a short token."""
    findings = result.get("audit_report") or []
    reconciliation = result.get("citation_reconciliation") or {}
    return {
        "coverage": {"facets": result.get("compliance_matrix"), "declared_items": result.get("checklist_coverage")},
        "uncertainty": result.get("uncertainty"),
        "limits": result.get("limits"),
        "evidence_bounds": result.get("evidence_bounds"),
        "citation_report": {"reconciliation": reconciliation, "verification": reconciliation.get("verification")},
        "ethics_report": {"ethics_approval": (result.get("declarations") or {}).get("ethics_approval"),
                          "informed_consent": (result.get("declarations") or {}).get("informed_consent"),
                          "trial_registration": result.get("trial_registration")},
        "declarations": result.get("declarations"),
        "severity_report": {"by_severity": result.get("severity_counts"), "by_type": result.get("finding_type_counts")},
        "revision_report": [{"finding_id": f.get("id"), "rule": f.get("rule"), "suggestion": f.get("fix")} for f in findings],
        "sources": result.get("sources"),
        "change_records": result.get("change_records"),
        "summary": {"status": result.get("status"), "status_reason": result.get("status_reason"),
                    "severity_counts": result.get("severity_counts"), "finding_type_counts": result.get("finding_type_counts"),
                    "coverage_counts": (result.get("coverage_counts") or {}),
                    "findings": [{"id": f.get("id"), "rule": f.get("rule"), "finding_type": finding_type(f),
                                  "severity": f.get("severity"), "location": f.get("location"), "suggestion": f.get("fix")}
                                 for f in findings]},
    }


def pick_heuristic(field: str, values: dict) -> tuple[str | None, Any]:
    lowered = field.casefold()
    for pattern, key in CONTRACT_HEURISTICS:
        if re.search(pattern, lowered):
            return key, values.get(key)
    return None, None
