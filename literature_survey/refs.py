# -*- coding: utf-8 -*-
"""Verified reference list for the Rachisu Track platform literature survey.

VERIFICATION STATUS (audited 2026-09-12; see verify_refs.py / verify_arxiv_batch.py):
  * 35 arXiv entries -> all resolved against the Semantic Scholar Graph API.
  * 34 DOI entries   -> all resolved against the Crossref REST API.
  *  1 entry (OECD)  -> an OECD Publishing report chapter with no DOI; cited by its
                        institutional author, which is correct for that series.

Three entries once carried a publisher or proceedings name in the author field.
The Crossref audit caught all three and they now carry their real author lists.
"""

# (ref_id, authors, title, venue_and_year, url)
REFS = [
    # === A. Construction digitalisation and integrated operations platforms ===
    ("P1", "L. Liu, Y. Liu",
     "Advancing digital construction project: Synergy mechanisms between integrated project delivery and digital management platforms",
     "Engineering, Construction and Architectural Management, vol. 33, pp. 6659-6682, 2026",
     "https://doi.org/10.1108/ECAM-03-2025-0384"),
    ("P2", "A. Badamasi, X. Xie, M. Kassem",
     "Leveraging construction site data for business intelligence using enterprise digital twins: Insights from UK contractor organisations",
     "Construction Research Congress 2026, ASCE, pp. 790-800, 2026",
     "https://doi.org/10.1061/9780784486979.076"),
    ("P3", "A. Ospanov, P. Alonso-Jorda, A. Zhumadillayeva",
     "SME-ERP-X: An integrated AI/ML-tamper-evident audit ledger-digital twin ERP architecture with financial feasibility analysis for SMEs",
     "Proc. 2026 IEEE 6th Int. Conf. on Smart Information Systems and Technologies (SIST), pp. 1-6, 2026",
     "https://doi.org/10.1109/SIST61674.2026.11596448"),

    # === B. Feature 1 - public procurement domain and tender data ===
    ("R1", "W. Lima, V. Silva, J. Silva, R. Lira, A. Paiva",
     "BidCorpus: A multifaceted learning dataset for public procurement",
     "Data in Brief, vol. 58, art. 111202, 2025",
     "https://doi.org/10.1016/j.dib.2024.111202"),
    ("R2", "OECD",
     "AI in public procurement, in: Governing with Artificial Intelligence",
     "OECD Publishing, Paris, 2025",
     "https://www.oecd.org/en/publications/2025/06/governing-with-artificial-intelligence_398fa287/full-report/ai-in-public-procurement_2e095543.html"),
    ("R3", "S. Saha",
     "On recent advances in public procurement: An exploration of the Government e-Marketplace in India",
     "Public Administration and Development, 2025",
     "https://doi.org/10.1002/pad.2113"),
    ("R4", "R. Nai, R. Meo, G. Morina, P. Pasteris",
     "Public tenders, complaints, machine learning and recommender systems: A case study in public administration",
     "Computer Law and Security Review, vol. 51, art. 105887, 2023",
     "https://doi.org/10.1016/j.clsr.2023.105887"),
    ("I1", "T. Hyppanen, J. Vilko",
     "AI in public procurement: Potential and adoption in the competitive tendering process",
     "Proc. 2025 IEEE Int. Conf. on Engineering, Technology and Innovation (ICE/ITMC), 2025",
     "https://doi.org/10.1109/ICE/ITMC65658.2025.11106613"),
    ("I2", "R. Roshan, M. Alam",
     "AI in public procurement: Case study of tender evaluation - An AI-assisted tender evaluation framework",
     "Proc. 2025 2nd Global AI Summit Int. Conf., IEEE, 2025",
     "https://doi.org/10.1109/AISummit66170.2025.11411639"),
    ("R6", "Y. Gao, Z. Jiang, Y. Cao, R. Sun",
     "An AI-driven integrated framework for procurement planning and tender document generation based on natural language processing",
     "Progress in Artificial Intelligence, 2026",
     "https://doi.org/10.1007/s13748-026-00457-5"),

    # === C. Feature 1 - automated acquisition from web portals ===
    ("R7", "L. Ning, Z. Liang, Z. Jiang, H. Qu et al.",
     "A survey of WebAgents: Towards next-generation AI agents for web automation with large foundation models",
     "ACM SIGKDD 2025; arXiv:2503.23350", "https://arxiv.org/abs/2503.23350"),
    ("R8", "W. Huang, Z. Gu, C. Peng, J. Liang et al.",
     "AutoScraper: A progressive understanding web agent for web scraper generation",
     "EMNLP 2024; arXiv:2404.12753", "https://arxiv.org/abs/2404.12753"),
    ("R9", "A. Bohra, M. Saroyan, D. Melkozerov, V. Karufanyan et al.",
     "WebLists: Extracting structured information from complex interactive websites using executable LLM agents",
     "arXiv:2504.12682, 2025", "https://arxiv.org/abs/2504.12682"),
    ("R10", "Y. Chen, B. Xu, X. Wang, Z. Mao",
     "An index-based approach for efficient and effective web content extraction",
     "arXiv:2512.06641, 2025", "https://arxiv.org/abs/2512.06641"),

    # === D. Feature 1 - document parsing pipelines ===
    ("R11", "N. Livathinos, C. Auer, M. Lysak, A. Nassar et al.",
     "Docling: An efficient open-source toolkit for AI-driven document conversion",
     "arXiv:2501.17887, 2025", "https://arxiv.org/abs/2501.17887"),
    ("R12", "L. Ouyang, Y. Qu, H. Zhou, J. Zhu et al.",
     "OmniDocBench: Benchmarking diverse PDF document parsing with comprehensive annotations",
     "IEEE/CVF CVPR 2025; arXiv:2412.07626", "https://arxiv.org/abs/2412.07626"),
    ("R13", "Z. Li, A. Abulaiti, Y. Lu, X. Chen et al.",
     "READoc: A unified benchmark for realistic document structured extraction",
     "ACL; arXiv:2409.05137, 2024", "https://arxiv.org/abs/2409.05137"),
    ("R14", "Q. Zhang, B. Wang, V. S.-J. Huang, J. Zhang et al.",
     "Document parsing unveiled: Techniques, challenges, and prospects for structured information extraction",
     "arXiv:2410.21169, 2024", "https://arxiv.org/abs/2410.21169"),
    ("R15", "Y. Fehlis, B. Bengfort, Z. Si, V. B. Eyorokon et al.",
     "Operationalizing document AI: A microservice architecture for OCR and LLM pipelines in production",
     "arXiv:2605.18818, 2026", "https://arxiv.org/abs/2605.18818"),
    ("I6", "Y. Li, W. Jiang, S. Song",
     "Review of semi-structured document information extraction techniques based on deep learning",
     "Proc. 2nd Int. Conf. on Machine Learning, Cloud Computing and Intelligent Mining (MLCCIM), IEEE, 2023",
     "https://doi.org/10.1109/MLCCIM60412.2023.00022"),

    # === E. Feature 1 - OCR ===
    ("R16", "D. Dong, M. Zheng, D. Xu, C. Luo et al.",
     "Qianfan-OCR: A unified end-to-end model for document intelligence",
     "arXiv:2603.13398, 2026", "https://arxiv.org/abs/2603.13398"),
    ("R17", "L. Sun, D. Wang, J. Huang, L. Zhang et al.",
     "When good OCR is not enough: Benchmarking OCR robustness for retrieval-augmented generation",
     "ACL 2026; arXiv:2605.00911", "https://arxiv.org/abs/2605.00911"),
    ("I3", "L. Gandikota, V. Gudipati, S. Aluvala, S. Ponugoti",
     "Spatial-aware financial document understanding: A region-segmented OCR-LLM pipeline with layout-encoded prompting",
     "Proc. 2026 IEEE Int. Conf. on Electro Information Technology (EIT), 2026",
     "https://doi.org/10.1109/EIT68936.2026.11670412"),

    # === F. Feature 1 - table structure recognition ===
    ("R18", "M. Soric, C. Gracianne, I. Manolescu, P. Senellart",
     "Benchmarking table extraction from heterogeneous scientific PDF documents",
     "ACM SIGKDD 2026; arXiv:2511.16134", "https://arxiv.org/abs/2511.16134"),
    ("R19", "P. Horn, J. Keuper",
     "Beyond string matching: Semantic evaluation of PDF table extraction",
     "arXiv:2603.18652, 2026", "https://arxiv.org/abs/2603.18652"),
    ("R20", "A. Singh, M. Shah, O. Sampath",
     "Spatial ModernBERT: Spatial-aware transformer for table and key-value extraction in financial documents at scale",
     "arXiv:2507.08865, 2025", "https://arxiv.org/abs/2507.08865"),
    ("I4", "M. Alexiou, E. Petrakis, N. Bourbakis",
     "An evaluation of table detection methods in document images",
     "Proc. 2023 IEEE 35th Int. Conf. on Tools with Artificial Intelligence (ICTAI), 2023",
     "https://doi.org/10.1109/ICTAI59109.2023.00016"),
    ("I5", "P. Jirachanchaisiri, N. Ly, A. Takasu",
     "TRH2TQA: Table recognition with hierarchical relationships to table question-answering on business table images",
     "Proc. IEEE/CVF Winter Conf. on Applications of Computer Vision (WACV), 2025",
     "https://doi.org/10.1109/WACV61041.2025.00857"),

    # === G. Feature 1 - key information extraction ===
    ("R21", "Y. Ji, Z. Xu, Z. Liu, Z. Chen et al.",
     "UNIKIE-BENCH: Benchmarking large multimodal models for key information extraction in visual documents",
     "ACL 2026; arXiv:2602.07038", "https://arxiv.org/abs/2602.07038"),
    ("R22", "A. Joshi, J. Kim, G. Eggert, J. Bajor et al.",
     "RealDocBench: A benchmark for field-level QA and layout understanding on real-world regulated documents",
     "arXiv:2606.07401, 2026", "https://arxiv.org/abs/2606.07401"),
    ("R23", "V. Aggarwal, J. Kulkarni, A. Mascarenhas, A. Narang et al.",
     "Information extraction from fiscal documents using LLMs",
     "arXiv:2511.10659, 2025", "https://arxiv.org/abs/2511.10659"),

    # === H. Feature 1 - confidence and calibration ===
    ("R24", "P. Roy, S. Martin, M. Rostami, S. Romo et al.",
     "Can you trust the confidence? ConfBench for vision-language models on document extraction",
     "arXiv:2608.01792, 2026", "https://arxiv.org/abs/2608.01792"),
    ("R25", "N. Kumar",
     "Beyond logprobs: A multi-signal confidence engine for LLM-based document field extraction",
     "arXiv:2606.24420, 2026", "https://arxiv.org/abs/2606.24420"),
    ("R26", "X. Liu, T. Chen, L. Da, C. Chen et al.",
     "Uncertainty quantification and confidence calibration in large language models: A survey",
     "ACM SIGKDD 2025; arXiv:2503.15850", "https://arxiv.org/abs/2503.15850"),

    # === I. Feature 1 - provenance and attribution ===
    ("R27", "A. Martin-Boyle, C. A. C. Leckey, M. Brown, H. Kaur",
     "PaperTrail: A claim-evidence interface for grounding provenance in LLM-based scholarly Q&A",
     "ACM CHI 2026; arXiv:2602.21045", "https://arxiv.org/abs/2602.21045"),
    ("R28", "H. Onweller, E. Lumer, A. Huber, P. Ramchandani et al.",
     "Cited but not verified: Parsing and evaluating source attribution in LLM deep research agents",
     "arXiv:2605.06635, 2026", "https://arxiv.org/abs/2605.06635"),
    ("R29", "Y. Wang, J. Zhang, T. Cai, Z. Liu et al.",
     "From agent traces to trust: A survey of evidence tracing and execution provenance in LLM agents",
     "arXiv:2606.04990, 2026", "https://arxiv.org/abs/2606.04990"),

    # === J. Feature 1 - retrieval over large corpora ===
    ("R30", "M. Akarsu, R. Karaman, C. Mierbach",
     "From BM25 to corrective RAG: Benchmarking retrieval strategies for text-and-table documents",
     "arXiv:2604.01733, 2026", "https://arxiv.org/abs/2604.01733"),
    ("R31", "P. Astrino", "Local hybrid retrieval-augmented document QA",
     "arXiv:2511.10297, 2025", "https://arxiv.org/abs/2511.10297"),

    # === K. Feature 1 - engineering drawings and CAD ===
    ("R32", "J. Mu, F. Yang, Y.-S. Zhang, J. Zhang et al.",
     "CADSpotting: Robust panoptic symbol spotting on large-scale CAD drawings",
     "Computational Visual Media; arXiv:2412.07377, 2024", "https://arxiv.org/abs/2412.07377"),
    ("R33", "M. T. Khan, L. Chen, Z. Yong, J.-M. Tan et al.",
     "From drawings to decisions: A hybrid vision-language framework for parsing 2D engineering drawings into structured manufacturing knowledge",
     "Robotics and Computer-Integrated Manufacturing; arXiv:2506.17374, 2025",
     "https://arxiv.org/abs/2506.17374"),
    ("R34", "M. JesherJoshua, V. Ragav, P. SyedIbrahim",
     "Advanced knowledge extraction of physical design drawings, translation and conversion to CAD formats using deep learning",
     "arXiv:2403.11291, 2024", "https://arxiv.org/abs/2403.11291"),
    ("R35", "D. Ying, L. Guanghua, Z.-X. He, R. Hasan et al.",
     "An efficient deep learning framework for text detection and recognition in engineering drawings",
     "Frontiers in Built Environment, 2026", "https://doi.org/10.3389/fbuil.2026.1839808"),

    # === L. Cross-feature - entity resolution and record linkage ===
    ("R36", "D. Karapiperis, L. Akritidis, P. Bozanis, V. Verykios",
     "ALER: An active learning hybrid system for efficient entity resolution",
     "Proc. VLDB Endowment; arXiv:2601.20664, 2026", "https://arxiv.org/abs/2601.20664"),
    ("R37", "N. Dasanaike", "EnsembleLink: Accurate record linkage without training data",
     "arXiv:2601.21138, 2026", "https://arxiv.org/abs/2601.21138"),
    ("R38", "H. Wang, R. Yang, H. Zheng, X. Ke",
     "Adaptive graph refinement and label propagation with LLMs for cost-effective entity resolution",
     "ACM SIGKDD 2026; arXiv:2605.25814", "https://arxiv.org/abs/2605.25814"),
    ("R39", "R. Peeters, C. Bizer", "Entity matching using large language models",
     "EDBT; arXiv:2310.11244, 2023", "https://arxiv.org/abs/2310.11244"),

    # === M. Contract risk and construction-domain NLP ===
    ("R40", "S. Liu, Z. Li, R.-Y. Ma, H. Zhao et al.",
     "ContractEval: Benchmarking LLMs for clause-level legal risk identification in commercial contracts",
     "NLLP Workshop 2025; arXiv:2508.03080", "https://arxiv.org/abs/2508.03080"),
    ("R41", "S. Wong, C. Zheng, X. Su, Y.-Q. Tang",
     "Construction contract risk identification based on knowledge-augmented language model",
     "Computers in Industry; arXiv:2309.12626, 2023", "https://arxiv.org/abs/2309.12626"),

    # === N. Feature 2 - project master, quantities and cost baselines ===
    ("P4", "S. Alathamneh, W. Collins, S. Azhar",
     "BIM-based quantity takeoff: Current state and future opportunities",
     "Automation in Construction, vol. 165, art. 105549, 2024",
     "https://doi.org/10.1016/j.autcon.2024.105549"),
    ("R5", "V. Radhamani, D. Manju, E. Blessie, R. Dharshini",
     "BIDIT: A bid evaluation decision support system using machine learning models",
     "Proc. SCMIM 2025, Springer, 2025", "https://doi.org/10.1007/978-981-96-9650-5_53"),
    ("R42", "B. L. Oo, A. T. Nguyen, Y. Ahn, B. T. H. Lim",
     "Predicting the number of bidders in construction competitive bidding using explainable machine learning models",
     "Construction Innovation, vol. 25, no. 7, pp. 158-188, 2025",
     "https://doi.org/10.1108/CI-10-2024-0325"),
    ("R43", "P. Jafary, D. Shojaei, A. Rajabifard, T. Ngo",
     "AI-augmented construction cost estimation: An ensemble NLP model to align quantity take-offs with cost indexes",
     "International Journal of Construction Management, 2025",
     "https://doi.org/10.1080/15623599.2025.2558070"),
    ("R44", "P. Jafary, D. Shojaei, A. Rajabifard, T. Ngo",
     "Artificial intelligence (AI) and machine learning in building information modeling (BIM)-based construction cost estimation: A systematic review",
     "Geo-spatial Information Science, 2026", "https://doi.org/10.1080/10095020.2026.2651578"),
    ("R45", "B. Lyu, Q. Yin, I. D. Tommelein, H. Liu et al.",
     "A granular framework for construction material price forecasting: Econometric and machine-learning approaches",
     "arXiv:2512.09360, 2025", "https://arxiv.org/abs/2512.09360"),

    # === O. Feature 3 - procurement, approvals and workflow ===
    ("P5", "S. Samudrala, U. Bhookya, M. Natu",
     "Mining patterns for proactive management of procure-to-pay exceptions",
     "Proc. 2024 IEEE Int. Conf. on Data Mining Workshops (ICDMW), pp. 600-605, 2024",
     "https://doi.org/10.1109/ICDMW65004.2024.00083"),
    ("P6", "R. Nugroho, A. Alamsyah, D. Tricahyono",
     "Governance-aligned agentic AI for procure-to-pay: An object-centric policy-as-code framework",
     "Proc. 2025 1st Int. Conf. on Data Science and Geoinformatics (ICDSG), IEEE, pp. 242-247, 2025",
     "https://doi.org/10.1109/ICDSG67714.2025.11381398"),
    ("P7", "C. Silvares, H. Sao Mamede, J. Costa",
     "Best practices for business process automation description - A case study",
     "Enterprise Information Systems, vol. 18, 2024",
     "https://doi.org/10.1080/17517575.2024.2400474"),

    # === P. Feature 4 - inventory and materials supply chain ===
    ("P8", "M. Ding, F. Jie",
     "Mitigating the supply chain uncertainties and risks in the construction projects: Case studies of Australian construction projects",
     "Cleaner Logistics and Supply Chain, vol. 16, art. 100237, 2025",
     "https://doi.org/10.1016/j.clscn.2025.100237"),

    # === Q. Feature 5 - workforce attendance, productivity and wages ===
    ("P9", "A. Kulinan, M. Park, P. Aung, G. Cha, S. Park",
     "Advancing construction site workforce safety monitoring through BIM and computer vision integration",
     "Automation in Construction, vol. 158, art. 105227, 2024",
     "https://doi.org/10.1016/j.autcon.2023.105227"),
    ("P10", "S. Malaekeh, P. Ghoddousi, A. Shirzadi Javid",
     "Incremental learning framework for edge AI-enabled worker tracking and productivity monitoring in digital construction",
     "Automation in Construction, vol. 190, art. 107147, 2026",
     "https://doi.org/10.1016/j.autcon.2026.107147"),
    ("P11", "E. Renjith, V. Joshi, V. Sharmila, A. Ghubade et al.",
     "IoT security-enabled attendance tracking unit for remote workforce management",
     "Proc. 2025 10th Int. Conf. on Science Technology Engineering and Mathematics (ICONSTEM), IEEE, 2025",
     "https://doi.org/10.1109/ICONSTEM65670.2025.11374784"),

    # === R. Feature 6 - payments, payables automation and reconciliation ===
    ("P12", "A. Elazouni, Y. Gajpal, A. Fares",
     "Negotiating win-win payment terms between construction contractors and subcontractors",
     "Automation in Construction, vol. 146, art. 104676, 2023",
     "https://doi.org/10.1016/j.autcon.2022.104676"),
    ("P13", "O. Dragomirescu, P. Craciun, A. Bologa",
     "Enhancing invoice processing automation through the integration of DevOps methodologies and machine learning",
     "Systems, vol. 13, no. 2, art. 87, 2025",
     "https://doi.org/10.3390/systems13020087"),
    ("P14", "M. Kevin, D. Sudiana",
     "VLM-APMatch: A vision-language model framework for cross-document matching and reconciliation in accounts payable",
     "Proc. 2026 Int. Conf. on Advancement in Data Science, E-learning and Information System (ICADEIS), IEEE, 2026",
     "https://doi.org/10.1109/ICADEIS71120.2026.11644559"),

    # === S. Feature 7 - tax and statutory compliance ===
    ("P15", "P. Jagtiani",
     "Digital compliance and revenue buoyancy under India's Goods and Services Tax: Evidence from 2017 to 2024",
     "Cogent Social Sciences, vol. 12, 2026",
     "https://doi.org/10.1080/23311886.2026.2700043"),
    ("P16", "J. Kaur, R. Khanna, R. Kumar, G. Sunil",
     "Role of blockchain technologies in Goods and Services Tax",
     "Proc. 2024 3rd Int. Conf. on Sentiment Analysis and Deep Learning (ICSADL), IEEE, pp. 607-612, 2024",
     "https://doi.org/10.1109/ICSADL61749.2024.00104"),

    # === T. Platform foundations - tenancy, access control, audit ===
    ("P17", "E. Ouh, B. Kok Siew Gan",
     "An exploratory study of architectural style and effort estimation for multi-tenant microservices-based software as a service (SaaS)",
     "Proc. 2023 IEEE 20th Int. Conf. on Software Architecture Companion (ICSA-C), pp. 159-166, 2023",
     "https://doi.org/10.1109/ICSA-C57050.2023.00043"),
    ("P18", "H. Kaf, K. Sabri, N. Obeid",
     "Temporal defeasible role-group-task access control: A logic-based framework for explainable authorization",
     "IEEE Access, vol. 14, pp. 28675-28700, 2026",
     "https://doi.org/10.1109/ACCESS.2026.3664759"),
    ("P19", "R. Zhao, M. Shoaib, V. Hoang, W. Hassan",
     "Rethinking tamper-evident logging: A high-performance, co-designed auditing system",
     "Proc. 2025 ACM SIGSAC Conf. on Computer and Communications Security (CCS), pp. 2624-2638, 2025",
     "https://doi.org/10.1145/3719027.3765024"),
]

REF_INDEX = {r[0]: i + 1 for i, r in enumerate(REFS)}


def cite(*keys):
    """Render a citation marker such as '[11], [24]' from reference keys."""
    nums = sorted(REF_INDEX[k] for k in keys)
    return "[" + ", ".join(str(n) for n in nums) + "]"


def rng(a, b):
    """Render an inclusive citation range such as '[12]-[17]'."""
    return "[%d]-[%d]" % (REF_INDEX[a], REF_INDEX[b])


def n(key):
    """Return the printed number of one reference."""
    return REF_INDEX[key]
