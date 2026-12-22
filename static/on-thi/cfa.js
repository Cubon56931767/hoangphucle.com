/* Sơ đồ kiến thức CFA Level I: chuyển từ artifact (tmp/on-thi/port.py). Tiến độ lưu trên trình duyệt. */
const EXAM_DATE = new Date(2027, 1, 25);

const TOPICS = [
{
  id:"ethics", code:"ETH", en:"Ethical and Professional Standards", vi:"Đạo đức và chuẩn mực nghề nghiệp",
  s:1, w:[10,15], old:[15,20], q:"18-27", isNew:true,
  big:{v:"Môn này kiểm tra bạn có áp dụng được Code of Ethics và 7 Standards vào tình huống cụ thể không: ai vi phạm, vi phạm điều nào, và nên làm gì.",
       e:"Tests whether you can apply the Code of Ethics and the seven Standards to real situations: who violated what, and what the member should do."},
  news:[
    {v:"Tỷ trọng giảm từ 15-20% xuống 10-15%.", e:"Weight falls from 15-20% to 10-15%."},
    {v:"Cập nhật theo Standards of Practice Handbook bản 12. Mỗi Standard là một module riêng, có bài tập riêng.", e:"Updated to the Standards of Practice Handbook (12th edition). Each Standard is now its own module with targeted practice problems."}
  ],
  concepts:[
    {t:"Code of Ethics", tv:"Bộ quy tắc đạo đức", v:"6 yêu cầu chung: chính trực và tôn trọng; đặt khách hàng và uy tín nghề lên trên bản thân; cẩn trọng và độc lập khi phân tích; hành nghề chuyên nghiệp và khuyến khích người khác làm vậy; giữ sự chính trực của thị trường vốn; duy trì và nâng cao năng lực.", e:"Six principles: act with integrity and respect; put clients and the profession above yourself; use reasonable care and independent judgment; practise professionally and encourage others to; promote the integrity of capital markets; maintain and improve competence."},
    {t:"Standard I: Professionalism", tv:"Tính chuyên nghiệp", v:"(A) Hiểu biết pháp luật: luật và Standards, cái nào chặt hơn thì theo; tách mình khỏi vi phạm (dissociate). (B) Độc lập và khách quan. (C) Không trình bày sai lệch, kể cả đạo văn. (D) Không có hành vi sai trái. (E) Năng lực (competence).", e:"(A) Knowledge of the Law: follow the stricter of law or Standards; dissociate from violations. (B) Independence and Objectivity. (C) Misrepresentation, including plagiarism. (D) Misconduct. (E) Competence."},
    {t:"Standard II: Integrity of Capital Markets", tv:"Sự chính trực của thị trường vốn", v:"(A) Thông tin trọng yếu chưa công bố (MNPI): không giao dịch và không khiến người khác giao dịch. Mosaic theory được phép: ghép thông tin công khai với thông tin chưa công bố nhưng không trọng yếu. (B) Không thao túng thị trường.", e:"(A) Material Nonpublic Information: do not act or cause others to act. The mosaic theory is allowed: combining public and non-material nonpublic information. (B) Market Manipulation."},
    {t:"Standard III: Duties to Clients", tv:"Nghĩa vụ với khách hàng", v:"(A) Trung thành, thận trọng và chu đáo. (B) Đối xử công bằng (fair dealing): công bằng, không bắt buộc giống hệt nhau. (C) Phù hợp (suitability). (D) Trình bày kết quả đầu tư trung thực. (E) Giữ bí mật thông tin khách hàng.", e:"(A) Loyalty, Prudence, and Care. (B) Fair Dealing: fair, not necessarily identical. (C) Suitability. (D) Performance Presentation. (E) Preservation of Confidentiality."},
    {t:"Standard IV: Duties to Employers", tv:"Nghĩa vụ với công ty", v:"(A) Trung thành: được chuẩn bị nghỉ việc, nhưng không lấy hồ sơ hay lôi kéo khách hàng khi còn làm. (B) Thù lao thêm: cần đồng ý bằng văn bản của mọi bên liên quan. (C) Trách nhiệm của người giám sát.", e:"(A) Loyalty: you may prepare to leave, but not take records or solicit clients while still employed. (B) Additional Compensation Arrangements: written consent from all parties involved. (C) Responsibilities of Supervisors."},
    {t:"Standard V: Investment Analysis, Recommendations, and Actions", tv:"Phân tích, khuyến nghị và hành động đầu tư", v:"(A) Cẩn trọng và có cơ sở hợp lý. (B) Trao đổi với khách: nêu rõ quy trình và rủi ro, tách sự thật khỏi ý kiến. (C) Lưu hồ sơ: nếu luật không quy định thì nên lưu ít nhất 7 năm.", e:"(A) Diligence and Reasonable Basis. (B) Communication with Clients: disclose process and risks, separate fact from opinion. (C) Record Retention: at least 7 years if no regulation applies."},
    {t:"Standard VI: Conflicts of Interest", tv:"Xung đột lợi ích", v:"(A) Công bố xung đột rõ ràng, dễ hiểu. (B) Thứ tự ưu tiên giao dịch: khách hàng, rồi công ty, rồi bản thân. (C) Phí giới thiệu (referral fees): công bố cho công ty, khách hàng và khách tiềm năng.", e:"(A) Disclosure of Conflicts. (B) Priority of Transactions: clients, then employer, then self. (C) Referral Fees: disclose to employer, clients and prospective clients."},
    {t:"Standard VII: Responsibilities as a CFA Institute Member or CFA Candidate", tv:"Trách nhiệm của hội viên và ứng viên", v:"(A) Không tiết lộ nội dung đề thi, không gian lận. (B) Nói đúng về CFA: không dùng 'CFA' như danh từ, không có danh hiệu một phần như 'CFA Level I', không hứa hẹn kết quả tốt hơn nhờ có CFA.", e:"(A) Conduct in CFA Institute programs: no sharing exam content, no cheating. (B) Reference to the designation: never use 'CFA' as a noun, no partial designation such as 'CFA Level I', no claims of superior performance from holding it."},
    {t:"GIPS", tv:"Chuẩn trình bày kết quả đầu tư toàn cầu", v:"Tự nguyện, áp dụng cho cả công ty (firm-wide), không cho cá nhân hay một sản phẩm. Gom danh mục cùng chiến lược vào composite. Không được tuyên bố tuân thủ một phần.", e:"Voluntary and firm-wide, not for individuals or single products. Portfolios with similar strategies are grouped into composites. No claims of partial compliance."}
  ],
  rules:[
    {v:"Luật và Standards khác nhau: theo cái chặt hơn.", e:"Law and Standards differ: follow the stricter."},
    {v:"Biết có vi phạm: tách mình ra (dissociate) và báo cấp trên hoặc bộ phận tuân thủ.", e:"Aware of a violation: dissociate and tell a supervisor or compliance."},
    {v:"Đổi khuyến nghị: báo cho mọi khách hàng liên quan gần như cùng lúc.", e:"Changed recommendation: tell all affected clients at about the same time."},
    {v:"Thù lao thêm từ bên ngoài: cần đồng ý bằng văn bản.", e:"Outside compensation: written consent required."}
  ],
  mnem:[
    {v:"7 Standards: “Please Invest Carefully, Every Investor Counts, Right?” = Professionalism, Integrity, Clients, Employers, Investment analysis, Conflicts, Responsibilities.", e:"Seven Standards: “Please Invest Carefully, Every Investor Counts, Right?” = Professionalism, Integrity, Clients, Employers, Investment analysis, Conflicts, Responsibilities."},
    {v:"Ưu tiên giao dịch: “Khách, Chủ, Mình”.", e:"Priority of transactions: “Clients, Employer, Me”."}
  ],
  traps:[
    {v:"Fair dealing là công bằng, không phải mọi khách được dịch vụ giống hệt nhau.", e:"Fair dealing means fair, not identical service for every client."},
    {v:"Mosaic theory hợp lệ. Chỉ vi phạm khi thông tin vừa trọng yếu vừa chưa công bố.", e:"The mosaic theory is legitimate. A violation needs information that is both material and nonpublic."},
    {v:"Đừng mặc định là có vi phạm: nhiều tình huống vẫn đúng quy định.", e:"Do not assume a violation: many situations comply."}
  ],
  quiz:{
    q:{v:"Một nhà phân tích đổi khuyến nghị một cổ phiếu từ Buy sang Sell. Cô gửi email ngay cho 10 khách hàng lớn nhất, 2 ngày sau mới báo cho các khách còn lại. Cô vi phạm Standard nào?", e:"An analyst changes a stock from Buy to Sell. She emails her 10 largest clients at once and tells the other clients two days later. Which Standard did she violate?"},
    o:["III(B) Fair Dealing","II(A) Material Nonpublic Information","VI(B) Priority of Transactions"], a:0,
    x:{v:"Khi đổi khuyến nghị, mọi khách hàng liên quan phải được báo công bằng, gần như cùng lúc. Ưu tiên khách lớn là vi phạm III(B). Cô không giao dịch cho bản thân nên VI(B) không liên quan.", e:"A changed recommendation must reach all affected clients fairly and at about the same time. Favouring large clients violates III(B). She made no personal trade, so VI(B) does not apply."}
  }
},
{
  id:"quant", code:"QM", en:"Quantitative Methods", vi:"Phương pháp định lượng",
  s:1, w:[11,14], old:[6,9], q:"20-25", isNew:true,
  big:{v:"Bộ công cụ cho mọi môn khác: đo lợi suất, giá trị thời gian của tiền, thống kê, xác suất, toán danh mục, mô phỏng, ước lượng và kiểm định.", e:"The toolkit for every other topic: return measures, time value of money, statistics, probability, portfolio math, simulation, estimation and testing."},
  news:[
    {v:"Tỷ trọng tăng từ 6-9% lên 11-14%.", e:"Weight rises from 6-9% to 11-14%."},
    {v:"Mở rộng mô phỏng (historical simulation, bootstrapping, Monte Carlo) và tối ưu hóa danh mục (portfolio optimization).", e:"Expanded simulation (historical simulation, bootstrapping, Monte Carlo) and portfolio optimization."},
    {v:"Module mới về khoa học dữ liệu tài chính, AI và mô hình ngôn ngữ lớn (LLMs).", e:"New module on financial data science, AI and large language models."},
    {v:"Các module đã được sắp xếp lại; danh sách cụ thể xem mục lục LES 2027.", e:"Modules were reorganised; see the 2027 LES table of contents for the exact list."}
  ],
  concepts:[
    {t:"Holding period return (HPR)", tv:"Lợi suất kỳ nắm giữ", v:"Lợi suất cho cả thời gian nắm giữ, gồm chênh lệch giá và thu nhập (cổ tức, coupon).", e:"Return over the whole holding period, including price change and income (dividends, coupons)."},
    {t:"Arithmetic vs geometric mean", tv:"Trung bình cộng và trung bình nhân", v:"Trung bình nhân đo tốc độ tăng trưởng gộp qua nhiều kỳ và luôn nhỏ hơn hoặc bằng trung bình cộng.", e:"The geometric mean measures compound growth over many periods and is always less than or equal to the arithmetic mean."},
    {t:"Money-weighted vs time-weighted return", tv:"Lợi suất theo tiền và theo thời gian", v:"MWR là IRR của dòng tiền nhà đầu tư, phụ thuộc thời điểm nạp, rút tiền. TWR nối các kỳ con bằng trung bình nhân, không phụ thuộc dòng tiền đó, nên dùng để đánh giá người quản lý quỹ.", e:"MWR is the IRR of the investor's cash flows and depends on when money is added or withdrawn. TWR links sub-period returns geometrically, ignores those flows, and is used to judge managers."},
    {t:"Real and continuously compounded returns", tv:"Lợi suất thực và lợi suất ghép lãi liên tục", v:"Lợi suất thực loại bỏ lạm phát. Lợi suất ghép lãi liên tục r = ln(1 + HPR) cộng được qua các kỳ.", e:"Real return removes inflation. The continuously compounded return r = ln(1 + HPR) can be added across periods."},
    {t:"Time value of money (TVM)", tv:"Giá trị thời gian của tiền", v:"Quy đổi tiền về cùng một thời điểm bằng chiết khấu hoặc ghép lãi: PV, FV, niên kim cuối kỳ (ordinary annuity), niên kim đầu kỳ (annuity due), dòng tiền vĩnh viễn (perpetuity).", e:"Moving cash flows to one point in time by discounting or compounding: PV, FV, ordinary annuity, annuity due, perpetuity."},
    {t:"Dispersion and shape", tv:"Độ phân tán và hình dạng phân phối", v:"Phương sai, độ lệch chuẩn, hệ số biến thiên (CV). Skewness dương: đuôi phải dài, mean > median. Excess kurtosis > 0: đuôi dày (fat tails), kết quả cực đoan nhiều hơn phân phối chuẩn.", e:"Variance, standard deviation, coefficient of variation. Positive skew: long right tail, mean > median. Excess kurtosis > 0: fat tails, more extreme outcomes than a normal distribution."},
    {t:"Covariance and correlation", tv:"Hiệp phương sai và hệ số tương quan", v:"Hệ số tương quan từ -1 đến +1. Tương quan càng thấp, đa dạng hóa càng giảm được nhiều rủi ro danh mục.", e:"Correlation runs from -1 to +1. The lower the correlation, the more diversification cuts portfolio risk."},
    {t:"Expected value", tv:"Giá trị kỳ vọng", v:"Trung bình có trọng số xác suất của các kết quả. Cây xác suất (probability tree) giúp tính kỳ vọng có điều kiện.", e:"Probability-weighted average of outcomes. Probability trees help with conditional expectations."},
    {t:"Simulation", tv:"Mô phỏng", v:"Monte Carlo: tạo nhiều kịch bản ngẫu nhiên từ phân phối giả định. Historical simulation: lấy mẫu từ dữ liệu quá khứ thật. Bootstrapping: lấy mẫu lại có hoàn lại (with replacement) từ mẫu sẵn có.", e:"Monte Carlo draws many random scenarios from assumed distributions. Historical simulation samples actual past data. Bootstrapping resamples the existing sample with replacement.", n:true},
    {t:"Sampling and the central limit theorem", tv:"Lấy mẫu và định lý giới hạn trung tâm", v:"Với mẫu đủ lớn (thường n ≥ 30), trung bình mẫu có phân phối xấp xỉ chuẩn. Sai số chuẩn (standard error) = s/√n.", e:"For large samples (usually n ≥ 30) the sample mean is approximately normal. Standard error = s/√n."},
    {t:"Hypothesis testing", tv:"Kiểm định giả thuyết", v:"Bác bỏ H0 khi p-value < α. Sai lầm loại I: bác bỏ H0 đúng (xác suất = α). Sai lầm loại II: không bác bỏ H0 sai. Power = 1 - P(loại II).", e:"Reject H0 when p-value < α. Type I error: rejecting a true H0 (probability α). Type II error: failing to reject a false H0. Power = 1 - P(Type II)."},
    {t:"Financial data science, AI and LLMs", tv:"Khoa học dữ liệu tài chính, AI và mô hình ngôn ngữ lớn", v:"Big data có khối lượng lớn, tốc độ nhanh, nhiều dạng. Học có giám sát (supervised) dùng dữ liệu có nhãn; học không giám sát (unsupervised) tìm cấu trúc trong dữ liệu không nhãn. LLM tạo văn bản nhưng có thể bịa thông tin (hallucination). Xem LOS cụ thể trong LES.", e:"Big data: high volume, velocity and variety. Supervised learning uses labelled data; unsupervised learning finds structure in unlabelled data. LLMs generate text but can hallucinate. Check the exact LOS in the LES.", n:true}
  ],
  formulas:[
    {n:"Holding period return", nv:"Lợi suất kỳ nắm giữ", f:"HPR = (P₁ − P₀ + D₁) / P₀"},
    {n:"Geometric mean return", nv:"Lợi suất trung bình nhân", f:"R_G = [(1 + R₁)(1 + R₂)…(1 + Rₙ)]^(1/n) − 1"},
    {n:"Real return", nv:"Lợi suất thực", f:"(1 + nominal) = (1 + real) × (1 + inflation)"},
    {n:"Continuously compounded return", nv:"Lợi suất ghép lãi liên tục", f:"r = ln(1 + HPR) = ln(P₁ / P₀)"},
    {n:"Effective annual rate", nv:"Lãi suất thực tế năm", f:"EAR = (1 + r/m)^m − 1      continuous: EAR = e^r − 1"},
    {n:"Future value", nv:"Giá trị tương lai", f:"FV = PV × (1 + r)^N"},
    {n:"Perpetuity", nv:"Dòng tiền vĩnh viễn", f:"PV = PMT / r"},
    {n:"Coefficient of variation", nv:"Hệ số biến thiên", f:"CV = σ / mean"},
    {n:"Correlation", nv:"Hệ số tương quan", f:"ρ = Cov(X, Y) / (σ_X × σ_Y)"},
    {n:"Two-asset portfolio variance", nv:"Phương sai danh mục 2 tài sản", f:"σ²_p = w₁²σ₁² + w₂²σ₂² + 2w₁w₂ρ₁₂σ₁σ₂"},
    {n:"Standard error of the mean", nv:"Sai số chuẩn của trung bình", f:"SE = s / √n"},
    {n:"Confidence interval", nv:"Khoảng tin cậy", f:"x̄ ± z × s/√n      z = 1.645 | 1.96 | 2.58  (90% | 95% | 99%)"}
  ],
  mnem:[
    {v:"Dấu tiền: “Ra trừ, vào cộng”. Thiếu dấu âm, BA II Plus báo Error 5.", e:"Signs: “Money out negative, money in positive”. A missing minus sign gives Error 5 on the BA II Plus."},
    {v:"“TWR chấm người quản lý, MWR phản ánh nhà đầu tư”.", e:"“TWR judges the manager, MWR reflects the investor”."},
    {v:"Sai lầm loại I = “kết tội người vô tội” (bác bỏ H0 đúng).", e:"Type I error = “convicting an innocent person” (rejecting a true H0)."}
  ],
  traps:[
    {v:"Niên kim đầu kỳ: bật BGN bằng [2nd] [PMT] rồi [2nd] [SET]; làm xong nhớ đổi lại END.", e:"Annuity due: switch to BGN with [2nd] [PMT], [2nd] [SET]; switch back to END afterwards."},
    {v:"Ghép lãi theo quý: N = số năm × 4 và I/Y = lãi năm / 4.", e:"Quarterly compounding: N = years × 4 and I/Y = annual rate / 4."},
    {v:"MWR cao hơn TWR khi nhà đầu tư nạp thêm tiền ngay trước kỳ lợi suất tốt.", e:"MWR beats TWR when the investor adds money just before a strong period."}
  ],
  quiz:{
    q:{v:"Bạn đầu tư USD 10,000 với lãi suất 6%/năm, ghép lãi theo quý, trong 5 năm. Giá trị tương lai gần nhất với:", e:"You invest USD 10,000 at 6% a year, compounded quarterly, for 5 years. The future value is closest to:"},
    o:["USD 13,382","USD 13,469","USD 13,499"], a:1,
    x:{v:"BA II Plus: [2nd] [FV] để xóa; 20 [N]; 1.5 [I/Y]; 10000 [+/-] [PV]; 0 [PMT]; [CPT] [FV] = 13,468.55. Đáp án 13,382 là ghép lãi theo năm; 13,499 là ghép lãi liên tục.", e:"BA II Plus: [2nd] [FV] to clear; 20 [N]; 1.5 [I/Y]; 10000 [+/-] [PV]; 0 [PMT]; [CPT] [FV] = 13,468.55. 13,382 uses annual compounding; 13,499 uses continuous compounding."}
  }
},
{
  id:"econ", code:"ECON", en:"Economics", vi:"Kinh tế học",
  s:1, w:[6,9], q:"11-16",
  big:{v:"Ba mảng: vi mô (doanh nghiệp, cấu trúc thị trường), vĩ mô (chu kỳ kinh tế, chính sách tài khóa và tiền tệ), và quốc tế (thương mại, dòng vốn, tỷ giá).", e:"Three areas: micro (firms and market structures), macro (business cycles, fiscal and monetary policy) and international (trade, capital flows, exchange rates)."},
  concepts:[
    {t:"Market structures", tv:"Cấu trúc thị trường", v:"Cạnh tranh hoàn hảo: nhiều công ty, sản phẩm giống nhau, P = MR = MC. Cạnh tranh độc quyền: sản phẩm khác biệt. Độc quyền nhóm (oligopoly): ít công ty, phụ thuộc lẫn nhau. Độc quyền (monopoly): một người bán, P > MC.", e:"Perfect competition: many firms, identical products, P = MR = MC. Monopolistic competition: differentiated products. Oligopoly: few interdependent firms. Monopoly: one seller, P > MC."},
    {t:"Profit maximization", tv:"Tối đa hóa lợi nhuận", v:"Mọi cấu trúc thị trường đều sản xuất ở mức MR = MC.", e:"Every market structure produces where MR = MC."},
    {t:"Breakeven, shutdown and exit", tv:"Hòa vốn, ngừng sản xuất và rời ngành", v:"Hòa vốn khi P = ATC. Ngắn hạn: ngừng sản xuất nếu P < AVC. Dài hạn: rời ngành nếu P < ATC.", e:"Breakeven at P = ATC. Short run: shut down if P < AVC. Long run: exit if P < ATC."},
    {t:"Concentration measures", tv:"Chỉ số tập trung thị trường", v:"Tỷ lệ tập trung N công ty (concentration ratio) và HHI (tổng bình phương thị phần). HHI càng cao, thị trường càng tập trung.", e:"N-firm concentration ratio and the HHI (sum of squared market shares). A higher HHI means a more concentrated market."},
    {t:"Business cycle", tv:"Chu kỳ kinh tế", v:"4 pha: mở rộng, đỉnh, suy thoái, đáy. Có chỉ báo dẫn dắt (leading), trùng (coincident) và trễ (lagging).", e:"Four phases: expansion, peak, contraction, trough. Leading, coincident and lagging indicators."},
    {t:"Fiscal policy", tv:"Chính sách tài khóa", v:"Chính phủ dùng chi tiêu và thuế. Tăng chi hoặc giảm thuế là mở rộng. Số nhân tài khóa (fiscal multiplier) cho biết GDP tăng bao nhiêu khi chi tiêu tăng 1 đơn vị.", e:"Government spending and taxes. Higher spending or lower taxes is expansionary. The fiscal multiplier shows how much GDP rises per unit of extra spending."},
    {t:"Monetary policy", tv:"Chính sách tiền tệ", v:"Ngân hàng trung ương dùng lãi suất điều hành, nghiệp vụ thị trường mở, dự trữ bắt buộc. Lãi suất điều hành thấp hơn lãi suất trung tính (neutral rate) là chính sách mở rộng.", e:"Central banks use the policy rate, open market operations and reserve requirements. A policy rate below the neutral rate is expansionary."},
    {t:"Comparative advantage", tv:"Lợi thế so sánh", v:"Quốc gia nên sản xuất hàng có chi phí cơ hội thấp hơn, kể cả khi không có lợi thế tuyệt đối.", e:"A country should produce what it makes at a lower opportunity cost, even without an absolute advantage."},
    {t:"Exchange rate quotes", tv:"Yết giá tỷ giá", v:"Tỷ giá A/B là số đơn vị A (đồng định giá, price currency) đổi 1 đơn vị B (đồng cơ sở, base currency). Ví dụ 1.10 USD/EUR nghĩa là 1 EUR = 1.10 USD.", e:"A/B is the number of units of A (price currency) per one unit of B (base currency). Example: 1.10 USD/EUR means 1 EUR = 1.10 USD."},
    {t:"Forward exchange rates", tv:"Tỷ giá kỳ hạn", v:"Theo ngang giá lãi suất có phòng ngừa (covered interest rate parity), đồng tiền có lãi suất cao hơn giao dịch kỳ hạn ở mức chiết khấu (forward discount).", e:"Under covered interest rate parity, the currency with the higher interest rate trades at a forward discount."}
  ],
  formulas:[
    {n:"Profit maximization", nv:"Tối đa hóa lợi nhuận", f:"MR = MC"},
    {n:"Herfindahl-Hirschman Index", nv:"Chỉ số HHI", f:"HHI = Σ (market share_i)²"},
    {n:"Fiscal multiplier", nv:"Số nhân tài khóa", f:"1 / [1 − c(1 − t)]      c = MPC, t = tax rate"},
    {n:"Neutral policy rate", nv:"Lãi suất trung tính", f:"Neutral rate = real trend growth + inflation target"},
    {n:"Quantity theory of money", nv:"Thuyết số lượng tiền", f:"M × V = P × Y"},
    {n:"Cross rate", nv:"Tỷ giá chéo", f:"(A/B) × (B/C) = A/C"},
    {n:"Forward rate (A = price, B = base)", nv:"Tỷ giá kỳ hạn", f:"F(A/B) = S(A/B) × [1 + i_A × (days/360)] / [1 + i_B × (days/360)]"}
  ],
  mnem:[
    {v:"“Ngắn hạn so AVC, dài hạn so ATC”.", e:"“Short run vs AVC, long run vs ATC”."},
    {v:"“Lãi cao, kỳ hạn rẻ”: đồng tiền lãi cao giao dịch kỳ hạn ở mức chiết khấu.", e:"“High rate, cheap forward”: the higher-rate currency trades at a forward discount."}
  ],
  traps:[
    {v:"Trong A/B, đồng cơ sở là B (đứng sau). Đọc ngược là sai cả bài.", e:"In A/B the base currency is B. Reading it backwards breaks the whole calculation."},
    {v:"Công ty vẫn nên sản xuất trong ngắn hạn nếu P ≥ AVC, kể cả khi đang lỗ.", e:"A firm should keep producing in the short run if P ≥ AVC, even at a loss."}
  ],
  quiz:{
    q:{v:"Một công ty cạnh tranh hoàn hảo có giá bán 10, AVC 9 và ATC 11. Công ty nên:", e:"A perfectly competitive firm has price 10, AVC 9 and ATC 11. The firm should:"},
    o:[{v:"Ngừng sản xuất ngay", e:"Shut down immediately"},{v:"Tiếp tục sản xuất trong ngắn hạn, rời ngành trong dài hạn nếu giá không đổi", e:"Keep producing in the short run, exit in the long run if the price stays"},{v:"Tiếp tục sản xuất cả trong dài hạn vì P > AVC", e:"Keep producing in the long run because P > AVC"}], a:1,
    x:{v:"P (10) > AVC (9) nên trong ngắn hạn công ty vẫn bù được chi phí biến đổi và một phần chi phí cố định. Nhưng P < ATC (11), nên về dài hạn công ty lỗ và nên rời ngành.", e:"P (10) > AVC (9), so in the short run the firm covers variable costs and part of fixed costs. P < ATC (11), so in the long run it loses money and should exit."}
  }
},
{
  id:"fsa", code:"FSA", en:"Financial Statement Analysis", vi:"Phân tích báo cáo tài chính",
  s:1, w:[11,14], q:"20-25",
  big:{v:"Đọc và phân tích 3 báo cáo tài chính, tính tỷ số, và hiểu lựa chọn kế toán (hàng tồn kho, tài sản dài hạn, thuế, thuê tài sản) làm thay đổi con số thế nào. Đề dùng IFRS trừ khi ghi US GAAP.", e:"Read and analyse the three statements, compute ratios, and see how accounting choices (inventory, long-lived assets, taxes, leases) change the numbers. Questions use IFRS unless they say US GAAP."},
  concepts:[
    {t:"The three statements", tv:"Ba báo cáo tài chính", v:"Báo cáo kết quả kinh doanh: hiệu quả trong kỳ. Bảng cân đối kế toán: tình hình tại một thời điểm, A = L + E. Báo cáo lưu chuyển tiền tệ: CFO, CFI, CFF.", e:"Income statement: performance over a period. Balance sheet: position at a point in time, A = L + E. Cash flow statement: CFO, CFI, CFF."},
    {t:"Revenue recognition", tv:"Ghi nhận doanh thu", v:"5 bước (IFRS 15): xác định hợp đồng, nghĩa vụ thực hiện, giá giao dịch, phân bổ giá, ghi nhận khi hoàn thành nghĩa vụ.", e:"Five steps (IFRS 15): identify the contract, the performance obligations, the transaction price, allocate the price, recognise revenue as obligations are satisfied."},
    {t:"Indirect method for CFO", tv:"Phương pháp gián tiếp tính CFO", v:"Bắt đầu từ lợi nhuận ròng, cộng chi phí không dùng tiền (khấu hao), trừ lãi bán tài sản, rồi điều chỉnh vốn lưu động: tài sản ngắn hạn tăng thì trừ, nợ ngắn hạn tăng thì cộng.", e:"Start from net income, add non-cash charges (depreciation), subtract gains on asset sales, then adjust working capital: subtract increases in current assets, add increases in current liabilities."},
    {t:"Interest and dividends in cash flows", tv:"Lãi và cổ tức trong báo cáo lưu chuyển tiền", v:"US GAAP: lãi trả, lãi nhận, cổ tức nhận vào CFO; cổ tức trả vào CFF. IFRS linh hoạt hơn: lãi và cổ tức trả ở CFO hoặc CFF; lãi và cổ tức nhận ở CFO hoặc CFI.", e:"US GAAP: interest paid, interest received and dividends received in CFO; dividends paid in CFF. IFRS: interest and dividends paid in CFO or CFF; interest and dividends received in CFO or CFI."},
    {t:"Free cash flow", tv:"Dòng tiền tự do", v:"FCFF là tiền dành cho mọi nhà cung cấp vốn. FCFE là tiền còn lại cho cổ đông sau các dòng tiền với chủ nợ.", e:"FCFF is cash available to all capital providers. FCFE is cash left for shareholders after flows to and from lenders."},
    {t:"Ratio analysis", tv:"Phân tích tỷ số", v:"5 nhóm: thanh khoản (liquidity), khả năng trả nợ dài hạn (solvency), hiệu quả hoạt động (activity), khả năng sinh lời (profitability), định giá (valuation).", e:"Five groups: liquidity, solvency, activity, profitability and valuation."},
    {t:"DuPont analysis", tv:"Phân tích DuPont", v:"Tách ROE thành biên lợi nhuận ròng × vòng quay tài sản × đòn bẩy tài chính để thấy ROE đến từ đâu.", e:"Splits ROE into net margin × asset turnover × financial leverage to show where ROE comes from."},
    {t:"Inventory methods", tv:"Phương pháp tính hàng tồn kho", v:"FIFO, bình quân gia quyền, LIFO. IFRS không cho dùng LIFO. Khi giá tăng, LIFO cho COGS cao hơn; lợi nhuận, thuế và tồn kho thấp hơn.", e:"FIFO, weighted average, LIFO. IFRS does not permit LIFO. With rising prices, LIFO gives higher COGS and lower profit, taxes and inventory."},
    {t:"Inventory write-downs", tv:"Ghi giảm hàng tồn kho", v:"IFRS: ghi theo giá thấp hơn giữa giá gốc và giá trị thuần có thể thực hiện (NRV); được hoàn nhập. US GAAP: không được hoàn nhập.", e:"IFRS: lower of cost and net realisable value; reversals allowed. US GAAP: reversals not allowed."},
    {t:"Capitalizing vs expensing", tv:"Vốn hóa hay ghi chi phí", v:"Vốn hóa đưa khoản chi lên tài sản rồi khấu hao dần: lợi nhuận năm đầu cao hơn, CFO cao hơn, CFI thấp hơn. Ghi chi phí làm điều ngược lại.", e:"Capitalising puts the outlay on the balance sheet and depreciates it: higher early profit, higher CFO, lower CFI. Expensing does the opposite."},
    {t:"Long-lived assets: IFRS vs US GAAP", tv:"Tài sản dài hạn: IFRS và US GAAP", v:"IFRS cho dùng mô hình đánh giá lại (revaluation) và cho hoàn nhập tổn thất (impairment), trừ goodwill. US GAAP chỉ dùng giá gốc và không hoàn nhập với tài sản đang sử dụng. IFRS vốn hóa chi phí phát triển (development) khi đủ điều kiện.", e:"IFRS allows the revaluation model and impairment reversals, except for goodwill. US GAAP uses cost only and bans reversals for assets held for use. IFRS capitalises development costs when criteria are met."},
    {t:"Deferred taxes", tv:"Thuế hoãn lại", v:"Thuế hoãn lại phải trả (DTL) phát sinh khi lợi nhuận kế toán cao hơn lợi nhuận tính thuế hiện tại, ví dụ khấu hao nhanh cho mục đích thuế. Tài sản thuế hoãn lại (DTA) là trường hợp ngược lại.", e:"A deferred tax liability arises when accounting profit exceeds taxable profit now, for example with accelerated tax depreciation. A deferred tax asset is the reverse."},
    {t:"Leases (lessee)", tv:"Thuê tài sản (bên đi thuê)", v:"IFRS 16: hầu hết hợp đồng thuê ghi nhận tài sản quyền sử dụng (right-of-use asset) và nợ thuê. US GAAP: chia finance lease và operating lease, cả hai đều lên bảng cân đối.", e:"IFRS 16: most leases create a right-of-use asset and a lease liability. US GAAP: finance or operating lease, both on the balance sheet."},
    {t:"Bonds payable", tv:"Trái phiếu phát hành", v:"Dùng phương pháp lãi suất thực (effective interest). Trái phiếu phát hành dưới mệnh giá: chi phí lãi lớn hơn coupon, giá trị ghi sổ tăng dần về mệnh giá.", e:"Effective interest method. A bond issued at a discount has interest expense above the coupon, and its carrying value rises toward par."},
    {t:"Financial reporting quality", tv:"Chất lượng báo cáo tài chính", v:"Dấu hiệu cảnh báo: CFO thấp hơn lợi nhuận ròng nhiều năm liền, phải thu tăng nhanh hơn doanh thu, thay đổi chính sách kế toán thường xuyên.", e:"Warning signs: CFO below net income for years, receivables growing faster than revenue, frequent accounting policy changes."}
  ],
  formulas:[
    {n:"Accounting equation", nv:"Phương trình kế toán", f:"Assets = Liabilities + Equity"},
    {n:"CFO, indirect method", nv:"CFO, phương pháp gián tiếp", f:"CFO = NI + non-cash charges − gains + losses\n      − Δ operating current assets + Δ operating current liabilities"},
    {n:"Free cash flow to the firm", nv:"Dòng tiền tự do cho doanh nghiệp", f:"FCFF = CFO + Int × (1 − t) − FCInv"},
    {n:"Free cash flow to equity", nv:"Dòng tiền tự do cho cổ đông", f:"FCFE = CFO − FCInv + net borrowing"},
    {n:"Three-step DuPont", nv:"DuPont 3 bước", f:"ROE = (NI / Sales) × (Sales / Assets) × (Assets / Equity)"},
    {n:"Liquidity ratios", nv:"Tỷ số thanh khoản", f:"Current = CA / CL      Quick = (Cash + ST investments + Receivables) / CL"},
    {n:"Interest coverage", nv:"Khả năng trả lãi", f:"Interest coverage = EBIT / Interest expense"},
    {n:"Days ratios", nv:"Số ngày", f:"DOH = 365 / Inventory turnover\nDSO = 365 / Receivables turnover\nDPO = 365 / Payables turnover"},
    {n:"Cash conversion cycle", nv:"Chu kỳ chuyển đổi tiền", f:"CCC = DOH + DSO − DPO"},
    {n:"Inventory relationship", nv:"Quan hệ hàng tồn kho", f:"Ending inventory = Beginning inventory + Purchases − COGS"},
    {n:"Basic EPS", nv:"EPS cơ bản", f:"Basic EPS = (NI − Preferred dividends) / Weighted average shares"}
  ],
  mnem:[
    {v:"LIFO khi giá tăng: “Chi phí cao, còn lại đều thấp” (lợi nhuận, thuế, tồn kho).", e:"LIFO with rising prices: “High COGS, everything else low” (profit, taxes, inventory)."},
    {v:"CCC = “Kho + Thu − Trả” (DOH + DSO − DPO).", e:"CCC = “Stock + Collect − Pay” (DOH + DSO − DPO)."},
    {v:"DuPont 3 bước: “Lãi, Quay, Đòn” (margin, turnover, leverage).", e:"Three-step DuPont: “Margin, Turnover, Leverage”."},
    {v:"US GAAP: “Chỉ cổ tức trả đi nằm ở CFF”.", e:"US GAAP: “Only dividends paid go to CFF”."}
  ],
  traps:[
    {v:"Mặc định là IFRS. Đáp án dùng LIFO trong câu IFRS là sai.", e:"Default is IFRS. A LIFO answer in an IFRS question is wrong."},
    {v:"Vốn hóa làm CFO cao hơn vì khoản chi chuyển sang CFI, dù tổng tiền không đổi.", e:"Capitalising raises CFO because the outflow moves to CFI, though total cash is unchanged."},
    {v:"Phương pháp gián tiếp: lãi bán tài sản phải trừ, lỗ phải cộng.", e:"Indirect method: subtract gains and add back losses on asset sales."}
  ],
  quiz:{
    q:{v:"Công ty có lợi nhuận ròng 100, khấu hao 20, lãi từ bán tài sản 5, phải thu tăng 10, phải trả người bán tăng 6. CFO theo phương pháp gián tiếp là:", e:"Net income is 100, depreciation 20, gain on an asset sale 5, receivables up 10, payables up 6. CFO under the indirect method is:"},
    o:["99","111","121"], a:1,
    x:{v:"CFO = 100 + 20 − 5 − 10 + 6 = 111. Đáp án 99 trừ nhầm phần phải trả tăng; 121 cộng nhầm khoản lãi bán tài sản.", e:"CFO = 100 + 20 − 5 − 10 + 6 = 111. 99 wrongly subtracts the payables increase; 121 wrongly adds the gain."}
  }
},
{
  id:"corpfin", code:"CF", en:"Corporate Finance", vi:"Tài chính doanh nghiệp",
  s:1, w:[6,9], q:"11-16",
  big:{v:"Doanh nghiệp được tổ chức và quản trị thế nào, huy động vốn ra sao, quản lý thanh khoản, chọn dự án đầu tư và cấu trúc vốn.", e:"How companies are organised and governed, how they raise capital, manage liquidity, choose investments and set capital structure."},
  news:[{v:"Đổi tên từ Corporate Issuers. Tài liệu cập nhật của CFA Institute không nêu thay đổi nội dung lớn.", e:"Renamed from Corporate Issuers. CFA Institute's update lists no major content changes."}],
  concepts:[
    {t:"Organizational forms", tv:"Loại hình doanh nghiệp", v:"Doanh nghiệp tư nhân, công ty hợp danh (general hoặc limited partnership), công ty cổ phần (corporation). Công ty cổ phần là pháp nhân riêng, cổ đông chịu trách nhiệm hữu hạn, có thể bị đánh thuế hai lần.", e:"Sole proprietorship, partnership (general or limited), corporation. A corporation is a separate legal entity with limited liability and possible double taxation."},
    {t:"Stakeholder conflicts", tv:"Xung đột giữa các bên liên quan", v:"Cổ đông và chủ nợ: cổ đông thích rủi ro cao hơn, chủ nợ thích an toàn. Vấn đề người đại diện (principal-agent): nhà quản lý có thể đặt lợi ích riêng lên trên cổ đông.", e:"Shareholders vs creditors: shareholders prefer more risk, creditors prefer safety. Principal-agent problem: managers may put their own interests above shareholders'."},
    {t:"Corporate governance", tv:"Quản trị công ty", v:"Hội đồng quản trị có thành viên độc lập và các ủy ban (kiểm toán, lương thưởng, đề cử). Bầu dồn phiếu (cumulative voting) giúp cổ đông nhỏ có người trong hội đồng.", e:"Board with independent directors and committees (audit, compensation, nomination). Cumulative voting helps minority shareholders win board seats."},
    {t:"Working capital and liquidity", tv:"Vốn lưu động và thanh khoản", v:"Nguồn thanh khoản sơ cấp (tiền, dòng tiền kinh doanh, hạn mức tín dụng) và thứ cấp (bán tài sản, đàm phán lại nợ). Chu kỳ chuyển đổi tiền càng ngắn càng cần ít vốn lưu động.", e:"Primary liquidity sources (cash, operating cash flow, credit lines) and secondary sources (asset sales, debt renegotiation). A shorter cash conversion cycle needs less working capital."},
    {t:"NPV and IRR", tv:"NPV và IRR", v:"Nhận dự án nếu NPV > 0, hoặc IRR > chi phí vốn. Khi hai dự án loại trừ nhau cho kết quả khác nhau, chọn theo NPV.", e:"Accept if NPV > 0, or if IRR > cost of capital. When mutually exclusive projects disagree, follow NPV."},
    {t:"Capital allocation pitfalls", tv:"Sai lầm khi phân bổ vốn", v:"Tính cả chi phí chìm (sunk cost), bỏ qua chi phí cơ hội, xử lý lạm phát không nhất quán, ưu tiên dự án quen thuộc thay vì dự án tốt nhất.", e:"Including sunk costs, ignoring opportunity costs, inconsistent inflation treatment, favouring familiar projects over the best ones."},
    {t:"Modigliani-Miller", tv:"Định lý Modigliani-Miller", v:"Không thuế: giá trị công ty không phụ thuộc cấu trúc vốn, chi phí vốn cổ phần tăng khi đòn bẩy tăng. Có thuế: nợ tạo lá chắn thuế (tax shield), V_L = V_U + tD.", e:"No taxes: firm value is independent of capital structure, and cost of equity rises with leverage. With taxes: debt adds a tax shield, V_L = V_U + tD."},
    {t:"Trade-off and pecking order", tv:"Lý thuyết đánh đổi và trật tự phân hạng", v:"Đánh đổi (static trade-off): vay đến khi lợi ích lá chắn thuế bằng chi phí kiệt quệ tài chính kỳ vọng. Trật tự phân hạng (pecking order): dùng vốn nội bộ trước, rồi vay nợ, phát hành cổ phiếu sau cùng.", e:"Static trade-off: borrow until the tax shield benefit equals expected financial distress costs. Pecking order: internal funds first, then debt, new equity last."},
    {t:"WACC", tv:"Chi phí vốn bình quân gia quyền", v:"Chi phí vốn trung bình theo tỷ trọng giá trị thị trường của nợ, cổ phiếu ưu đãi và cổ phiếu thường. Chi phí nợ tính sau thuế.", e:"Average cost of capital weighted by market values of debt, preferred and common equity, using the after-tax cost of debt."}
  ],
  formulas:[
    {n:"Net present value", nv:"Giá trị hiện tại ròng", f:"NPV = Σ CF_t / (1 + r)^t − initial outlay"},
    {n:"Internal rate of return", nv:"Tỷ suất hoàn vốn nội bộ", f:"IRR = r such that NPV = 0"},
    {n:"WACC", nv:"Chi phí vốn bình quân", f:"WACC = w_d × r_d × (1 − t) + w_p × r_p + w_e × r_e"},
    {n:"MM Proposition I with taxes", nv:"MM mệnh đề I có thuế", f:"V_L = V_U + t × D"},
    {n:"MM Proposition II, no taxes", nv:"MM mệnh đề II, không thuế", f:"r_e = r_0 + (r_0 − r_d) × D/E"},
    {n:"MM Proposition II with taxes", nv:"MM mệnh đề II có thuế", f:"r_e = r_0 + (r_0 − r_d) × (1 − t) × D/E"}
  ],
  mnem:[
    {v:"Pecking order: “Tiền nhà trước, đi vay sau, bán cổ phần cuối”.", e:"Pecking order: “Own cash first, borrow next, sell shares last”."},
    {v:"“NPV thắng IRR” khi hai tiêu chí mâu thuẫn.", e:"“NPV beats IRR” when they conflict."}
  ],
  traps:[
    {v:"Không đưa chi phí chìm vào phân tích dự án; chi phí cơ hội thì phải đưa vào.", e:"Leave out sunk costs; include opportunity costs."},
    {v:"Dòng tiền đổi dấu nhiều lần có thể có nhiều IRR hoặc không có IRR.", e:"Cash flows that change sign more than once can have several IRRs or none."}
  ],
  quiz:{
    q:{v:"Hai dự án loại trừ nhau. Dự án A: NPV = 50, IRR = 15%. Dự án B: NPV = 40, IRR = 20%. Công ty nên chọn:", e:"Two mutually exclusive projects. A: NPV = 50, IRR = 15%. B: NPV = 40, IRR = 20%. The company should choose:"},
    o:[{v:"Dự án A", e:"Project A"},{v:"Dự án B", e:"Project B"},{v:"Cả hai dự án", e:"Both projects"}], a:0,
    x:{v:"Khi NPV và IRR mâu thuẫn, chọn theo NPV vì NPV đo trực tiếp giá trị tăng thêm cho cổ đông. Hai dự án loại trừ nhau nên không thể chọn cả hai.", e:"When NPV and IRR conflict, follow NPV because it measures the value added for shareholders directly. The projects are mutually exclusive, so both cannot be chosen."}
  }
},
{
  id:"equities", code:"EQ", en:"Equities", vi:"Cổ phiếu",
  s:2, w:[11,14], q:"20-25", isNew:true,
  big:{v:"Thị trường cổ phiếu vận hành thế nào, chỉ số, hiệu quả thị trường, phân tích ngành và công ty, và định giá cổ phiếu.", e:"How equity markets work, indexes, market efficiency, industry and company analysis, and equity valuation."},
  news:[
    {v:"Đổi tên từ Equity Investments và cập nhật mạnh, nhiều ví dụ thực tế (hàng không, dược, công nghệ, hàng tiêu dùng, tiện ích).", e:"Renamed from Equity Investments and substantially updated with real-world examples (airlines, pharmaceuticals, technology, consumer goods, utilities)."},
    {v:"Định giá dựa trên dự phóng báo cáo tài chính và phân tích kịch bản có trọng số xác suất.", e:"Valuation grounded in financial statement forecasting and probability-weighted scenarios."},
    {v:"Module mới: báo cáo phân tích cổ phiếu; ước tính chi phí vốn chủ sở hữu bằng CAPM và mô hình đa nhân tố.", e:"New modules: equity research reports; estimating cost of equity with CAPM and multi-factor models."}
  ],
  concepts:[
    {t:"Market organization and orders", tv:"Tổ chức thị trường và lệnh giao dịch", v:"Thị trường sơ cấp (phát hành mới) và thứ cấp (giao dịch lại). Lệnh thị trường (market), lệnh giới hạn (limit), lệnh dừng (stop).", e:"Primary market (new issues) and secondary market (trading). Market, limit and stop orders."},
    {t:"Buying on margin", tv:"Mua ký quỹ", v:"Vay tiền công ty môi giới để mua cổ phiếu. Đòn bẩy = 1 / tỷ lệ ký quỹ ban đầu. Giá giảm đến mức ký quỹ duy trì thì bị gọi ký quỹ (margin call).", e:"Borrowing from a broker to buy shares. Leverage = 1 / initial margin. A margin call comes when equity falls to the maintenance margin."},
    {t:"Index weighting", tv:"Cách tính trọng số chỉ số", v:"Theo giá (price-weighted): cổ phiếu giá cao chi phối. Theo vốn hóa (market-cap weighted): công ty lớn chi phối. Bằng nhau (equal-weighted): công ty nhỏ có tỷ trọng cao hơn, cần tái cân bằng thường xuyên.", e:"Price-weighted: high-priced stocks dominate. Market-cap weighted: large companies dominate. Equal-weighted: small companies get more weight and frequent rebalancing is needed."},
    {t:"Market efficiency", tv:"Thị trường hiệu quả", v:"Dạng yếu: giá phản ánh giá quá khứ, phân tích kỹ thuật vô ích. Dạng vừa: phản ánh mọi thông tin công khai, phân tích cơ bản khó thắng thường xuyên. Dạng mạnh: phản ánh cả thông tin nội bộ.", e:"Weak form: prices reflect past prices, so technical analysis fails. Semi-strong: all public information, so fundamental analysis cannot win consistently. Strong: includes private information."},
    {t:"Industry analysis", tv:"Phân tích ngành", v:"Porter's Five Forces và PESTLE. Bản 2027 gắn các khung này vào câu chuyện định giá, không học riêng lẻ.", e:"Porter's Five Forces and PESTLE. In 2027 they are tied to the valuation narrative rather than taught on their own.", n:true},
    {t:"Forecasting and scenarios", tv:"Dự phóng và phân tích kịch bản", v:"Dự phóng riêng doanh thu, biên lợi nhuận, đầu tư và tài trợ, rồi định giá theo nhiều kịch bản có trọng số xác suất.", e:"Forecast revenue, margins, investment and financing separately, then value the company across probability-weighted scenarios.", n:true},
    {t:"Cost of equity", tv:"Chi phí vốn chủ sở hữu", v:"CAPM: lãi suất phi rủi ro + beta × phần bù rủi ro thị trường. Mô hình đa nhân tố thêm các nhân tố khác như quy mô hoặc giá trị.", e:"CAPM: risk-free rate + beta × equity risk premium. Multi-factor models add factors such as size or value.", n:true},
    {t:"Equity research reports", tv:"Báo cáo phân tích cổ phiếu", v:"Báo cáo khởi tạo (initiating coverage), khác biệt giữa sell-side và buy-side, và người bán khống chủ động (activist short sellers).", e:"Initiating coverage, sell-side versus buy-side research, and activist short sellers.", n:true},
    {t:"Dividend discount model", tv:"Mô hình chiết khấu cổ tức", v:"Gordon growth: giá trị = cổ tức năm sau / (r − g), cần r > g. Cổ phiếu ưu đãi: D / r.", e:"Gordon growth: value = next year's dividend / (r − g), which requires r > g. Preferred stock: D / r."},
    {t:"Multiples", tv:"Định giá theo hệ số", v:"P/E, P/B, P/S, EV/EBITDA. So với công ty cùng ngành, hoặc với giá trị hợp lý (justified) suy ra từ các yếu tố cơ bản.", e:"P/E, P/B, P/S, EV/EBITDA. Compared with peers, or with justified values from fundamentals."},
    {t:"Sustainable growth", tv:"Tăng trưởng bền vững", v:"g = tỷ lệ lợi nhuận giữ lại (b) × ROE.", e:"g = retention ratio (b) × ROE."}
  ],
  formulas:[
    {n:"Leverage ratio", nv:"Tỷ lệ đòn bẩy", f:"Leverage ratio = 1 / initial margin"},
    {n:"Margin call price", nv:"Giá bị gọi ký quỹ", f:"P = P₀ × (1 − initial margin) / (1 − maintenance margin)"},
    {n:"Price-weighted index", nv:"Chỉ số theo giá", f:"Index = Σ prices / divisor"},
    {n:"Gordon growth model", nv:"Mô hình tăng trưởng Gordon", f:"V₀ = D₁ / (r − g) = D₀ × (1 + g) / (r − g)"},
    {n:"Preferred stock", nv:"Cổ phiếu ưu đãi", f:"V₀ = D / r"},
    {n:"Sustainable growth", nv:"Tăng trưởng bền vững", f:"g = b × ROE      b = 1 − payout ratio"},
    {n:"Justified forward P/E", nv:"P/E hợp lý", f:"P₀ / E₁ = (D₁ / E₁) / (r − g)"},
    {n:"CAPM cost of equity", nv:"Chi phí vốn chủ sở hữu theo CAPM", f:"r_e = r_f + β × [E(R_m) − r_f]"},
    {n:"Enterprise value", nv:"Giá trị doanh nghiệp", f:"EV = equity + preferred + debt − cash and short-term investments   (market values)"}
  ],
  mnem:[
    {v:"3 dạng hiệu quả: “Yếu, Vừa, Mạnh” = “Quá khứ, Công khai, Tất cả”.", e:"Three forms: “Weak, Semi-strong, Strong” = “Past prices, Public, Everything”."},
    {v:"Gordon dùng cổ tức NĂM SAU: “D một, không phải D không”.", e:"Gordon uses NEXT year's dividend: “D-one, not D-zero”."}
  ],
  traps:[
    {v:"Đề cho D₀ (cổ tức vừa trả) thì phải nhân (1 + g) trước.", e:"If you are given D₀ (just paid), multiply by (1 + g) first."},
    {v:"Công thức giá bị gọi ký quỹ có ký quỹ duy trì ở mẫu số.", e:"The margin call formula has the maintenance margin in the denominator."}
  ],
  quiz:{
    q:{v:"Cổ phiếu vừa trả cổ tức 2.00 (D₀). Cổ tức tăng đều 5%/năm, lợi suất yêu cầu 10%. Giá trị cổ phiếu theo mô hình Gordon là:", e:"A stock just paid a dividend of 2.00 (D₀). Dividends grow at 5% a year and the required return is 10%. The Gordon growth value is:"},
    o:["40.00","42.00","21.00"], a:1,
    x:{v:"V₀ = 2.00 × 1.05 / (0.10 − 0.05) = 2.10 / 0.05 = 42.00. Đáp án 40.00 dùng nhầm D₀; 21.00 chia cho r thay vì r − g.", e:"V₀ = 2.00 × 1.05 / (0.10 − 0.05) = 2.10 / 0.05 = 42.00. 40.00 wrongly uses D₀; 21.00 divides by r instead of r − g."}
  }
},
{
  id:"fixed-income", code:"FI", en:"Fixed Income", vi:"Thu nhập cố định (trái phiếu)",
  s:2, w:[11,14], q:"20-25",
  big:{v:"Đặc điểm trái phiếu, định giá và lợi suất, cấu trúc kỳ hạn, chênh lệch lợi suất, rủi ro lãi suất (duration, convexity), rủi ro tín dụng và chứng khoán hóa.", e:"Bond features, pricing and yields, term structure, spreads, interest rate risk (duration, convexity), credit risk and securitisation."},
  concepts:[
    {t:"Bond features and covenants", tv:"Đặc điểm và điều khoản trái phiếu", v:"Tổ chức phát hành, kỳ hạn, mệnh giá, coupon, thứ tự ưu tiên. Điều khoản khẳng định (affirmative) yêu cầu phải làm; điều khoản hạn chế (negative) cấm làm.", e:"Issuer, maturity, par, coupon, seniority. Affirmative covenants require actions; negative covenants restrict them."},
    {t:"Embedded options", tv:"Quyền chọn đi kèm", v:"Callable là quyền của tổ chức phát hành nên giá thấp hơn trái phiếu thường. Putable là quyền của nhà đầu tư nên giá cao hơn.", e:"A call is the issuer's option, so the bond is cheaper than a straight bond. A put is the investor's option, so the bond is dearer."},
    {t:"Price and yield", tv:"Giá và lợi suất", v:"Giá và lợi suất ngược chiều. Coupon > YTM: giá trên mệnh giá (premium). Coupon < YTM: dưới mệnh giá (discount).", e:"Price and yield move inversely. Coupon > YTM: premium. Coupon < YTM: discount."},
    {t:"Yield to maturity", tv:"Lợi suất đến khi đáo hạn", v:"YTM giả định giữ đến đáo hạn, không vỡ nợ, và tái đầu tư coupon đúng bằng YTM.", e:"YTM assumes holding to maturity, no default, and reinvesting coupons at the YTM."},
    {t:"Full and flat price", tv:"Giá đầy đủ và giá sạch", v:"Giá đầy đủ (full) = giá sạch (flat) + lãi tích lũy (accrued interest).", e:"Full price = flat price + accrued interest."},
    {t:"Spot, forward and par rates", tv:"Lãi suất giao ngay, kỳ hạn và ngang giá", v:"Lãi suất giao ngay (spot) chiết khấu từng dòng tiền. Lãi suất kỳ hạn (forward) suy ra từ spot theo nguyên tắc không chênh lệch giá.", e:"Spot rates discount each cash flow. Forward rates follow from spot rates by no-arbitrage."},
    {t:"Yield spreads", tv:"Chênh lệch lợi suất", v:"G-spread: so với trái phiếu chính phủ. I-spread: so với lãi suất swap. Z-spread: chênh lệch cố định cộng vào cả đường spot. OAS = Z-spread − chi phí quyền chọn.", e:"G-spread: over government bonds. I-spread: over swap rates. Z-spread: a constant spread over the whole spot curve. OAS = Z-spread − option cost."},
    {t:"Duration", tv:"Thời lượng", v:"Macaulay: thời gian bình quân gia quyền nhận dòng tiền. Modified: % thay đổi giá khi lợi suất đổi 1%. Effective: dùng cho trái phiếu có quyền chọn.", e:"Macaulay: weighted average time to receive cash flows. Modified: % price change for a 1% yield change. Effective: for bonds with embedded options."},
    {t:"Convexity", tv:"Độ lồi", v:"Bổ sung cho duration khi lợi suất đổi nhiều. Độ lồi dương có lợi cho người nắm giữ. Trái phiếu callable có độ lồi âm khi lợi suất thấp.", e:"Corrects duration for larger yield changes. Positive convexity benefits holders. Callable bonds show negative convexity at low yields."},
    {t:"Duration gap", tv:"Khoảng cách thời lượng", v:"Thời gian đầu tư ngắn hơn Macaulay duration: rủi ro giá chiếm ưu thế. Dài hơn: rủi ro tái đầu tư chiếm ưu thế.", e:"Horizon shorter than Macaulay duration: price risk dominates. Longer: reinvestment risk dominates."},
    {t:"Credit risk", tv:"Rủi ro tín dụng", v:"Tổn thất kỳ vọng = xác suất vỡ nợ × tổn thất khi vỡ nợ (LGD). Hạng đầu tư: từ BBB− (Baa3) trở lên. Phân tích 4C: capacity, capital, collateral, covenants.", e:"Expected loss = probability of default × loss given default. Investment grade: BBB− (Baa3) or higher. Four Cs: capacity, capital, collateral, covenants."},
    {t:"Securitization and prepayment", tv:"Chứng khoán hóa và trả nợ trước hạn", v:"MBS chịu rủi ro trả trước. Lãi suất giảm: người vay trả sớm, rủi ro co lại (contraction). Lãi suất tăng: trả chậm, rủi ro kéo dài (extension).", e:"MBS carry prepayment risk. Falling rates: faster prepayment, contraction risk. Rising rates: slower prepayment, extension risk."}
  ],
  formulas:[
    {n:"Bond price", nv:"Giá trái phiếu", f:"P = Σ C / (1 + r)^t + FV / (1 + r)^N"},
    {n:"Current yield", nv:"Lợi suất hiện hành", f:"Current yield = annual coupon / flat price"},
    {n:"Modified duration", nv:"Modified duration", f:"ModDur = MacDur / (1 + r)      r = yield per period"},
    {n:"Approximate modified duration", nv:"Modified duration xấp xỉ", f:"ApproxModDur = (PV₋ − PV₊) / (2 × Δy × PV₀)"},
    {n:"Approximate convexity", nv:"Độ lồi xấp xỉ", f:"ApproxCon = (PV₋ + PV₊ − 2 × PV₀) / [(Δy)² × PV₀]"},
    {n:"Price change estimate", nv:"Ước tính % thay đổi giá", f:"%ΔP ≈ −ModDur × Δy + ½ × Convexity × (Δy)²"},
    {n:"Money duration", nv:"Money duration", f:"MoneyDur = ModDur × full price"},
    {n:"Price value of a basis point", nv:"PVBP", f:"PVBP ≈ (PV₋ − PV₊) / 2      Δy = 1 bp"},
    {n:"Expected loss", nv:"Tổn thất kỳ vọng", f:"Expected loss = PD × LGD      LGD = 1 − recovery rate"},
    {n:"Spot and forward rates", nv:"Lãi suất spot và forward", f:"(1 + S₂)² = (1 + S₁) × (1 + 1y1y)"}
  ],
  mnem:[
    {v:"“Lãi lên, giá xuống”.", e:"“Yields up, prices down”."},
    {v:"Quyền chọn: “Ai giữ quyền, người đó lợi”. Callable rẻ hơn, putable đắt hơn.", e:"Options: “Whoever holds the option benefits”. Callable is cheaper, putable is dearer."},
    {v:"Trả trước: “Lãi giảm thì co, lãi tăng thì kéo”.", e:"Prepayment: “Rates fall, it contracts; rates rise, it extends”."}
  ],
  traps:[
    {v:"Δy viết dạng thập phân: 100 bp = 0.01, bình phương thành 0.0001.", e:"Use decimals: 100 bp = 0.01, squared = 0.0001."},
    {v:"Macaulay duration tính theo số kỳ thì chia cho số kỳ mỗi năm để ra số năm.", e:"Macaulay duration in periods must be divided by periods per year to get years."}
  ],
  quiz:{
    q:{v:"Trái phiếu có modified duration 7 và độ lồi 60. Lợi suất tăng 100 bp. % thay đổi giá gần nhất với:", e:"A bond has modified duration 7 and convexity 60. Yields rise by 100 bp. The % price change is closest to:"},
    o:["−7.30%","−6.70%","−7.00%"], a:1,
    x:{v:"%ΔP ≈ −7 × 0.01 + ½ × 60 × (0.01)² = −0.07 + 0.003 = −6.70%. Đáp án −7.00% bỏ qua độ lồi; −7.30% trừ nhầm phần độ lồi.", e:"%ΔP ≈ −7 × 0.01 + ½ × 60 × (0.01)² = −0.07 + 0.003 = −6.70%. −7.00% ignores convexity; −7.30% subtracts the convexity term."}
  }
},
{
  id:"derivatives", code:"DER", en:"Derivatives and Risk Management", vi:"Phái sinh và quản trị rủi ro",
  s:2, w:[6,9], old:[5,8], q:"11-16",
  big:{v:"Hợp đồng kỳ hạn (forward), tương lai (futures), hoán đổi (swap) và quyền chọn (option): đặc điểm, định giá theo nguyên tắc không chênh lệch giá (no-arbitrage), và cách dùng để quản trị rủi ro.", e:"Forwards, futures, swaps and options: their features, no-arbitrage pricing, and how they are used to manage risk."},
  news:[{v:"Đổi tên từ Derivatives; tỷ trọng từ 5-8% thành 6-9%.", e:"Renamed from Derivatives; weight moves from 5-8% to 6-9%."}],
  concepts:[
    {t:"Forward commitments vs contingent claims", tv:"Cam kết kỳ hạn và quyền có điều kiện", v:"Forward, futures, swap: cả hai bên bắt buộc thực hiện. Option: người mua có quyền, không có nghĩa vụ.", e:"Forwards, futures and swaps bind both sides. Options give the buyer a right, not an obligation."},
    {t:"Futures vs forwards", tv:"Futures và forward", v:"Futures chuẩn hóa, giao dịch trên sàn, thanh toán lãi lỗ hằng ngày (mark-to-market), có ký quỹ. Forward giao dịch phi tập trung (OTC), có rủi ro đối tác.", e:"Futures are standardised, exchange-traded and marked to market daily with margin. Forwards trade OTC and carry counterparty risk."},
    {t:"Arbitrage and replication", tv:"Chênh lệch giá và sao chép", v:"Hai tài sản cho cùng dòng tiền phải cùng giá (law of one price). Phái sinh được định giá bằng danh mục sao chép, không phụ thuộc khẩu vị rủi ro.", e:"Assets with identical cash flows must have the same price. Derivatives are priced by replication, independent of risk preferences."},
    {t:"Cost of carry", tv:"Chi phí nắm giữ", v:"Giá forward tăng theo chi phí nắm giữ (lưu kho, chi phí vốn) và giảm theo lợi ích nắm giữ (cổ tức, coupon, convenience yield).", e:"The forward price rises with carrying costs (storage, financing) and falls with benefits (dividends, coupons, convenience yield)."},
    {t:"Forward price vs forward value", tv:"Giá forward và giá trị forward", v:"Giá forward cố định lúc ký, khi đó giá trị hợp đồng bằng 0. Giá trị thay đổi khi giá tài sản cơ sở thay đổi trong suốt hợp đồng.", e:"The forward price is fixed at inception, when the contract's value is zero. The value changes as the underlying moves."},
    {t:"Swaps", tv:"Hợp đồng hoán đổi", v:"Một swap là chuỗi hợp đồng forward. Lãi suất swap được đặt sao cho giá trị ban đầu bằng 0.", e:"A swap is a series of forwards. The swap rate is set so the initial value is zero."},
    {t:"Option value", tv:"Giá trị quyền chọn", v:"Giá trị = giá trị nội tại (intrinsic value) + giá trị thời gian (time value). Biến động (volatility) tăng làm cả call và put tăng giá. Lãi suất tăng: call tăng, put giảm.", e:"Value = intrinsic value + time value. Higher volatility raises both calls and puts. Higher rates raise calls and lower puts."},
    {t:"Put-call parity", tv:"Ngang giá quyền chọn mua và bán", v:"Cổ phiếu + put = call + trái phiếu không coupon trả X khi đáo hạn. Dùng để tìm giá một quyền chọn khi biết giá cái kia.", e:"Stock + put = call + zero-coupon bond paying X. Use it to find one option's price from the other."},
    {t:"One-period binomial model", tv:"Mô hình nhị phân một kỳ", v:"Giá tài sản lên (u) hoặc xuống (d). Xác suất trung hòa rủi ro q dùng để tính kỳ vọng, rồi chiết khấu theo lãi suất phi rủi ro.", e:"The underlying moves up (u) or down (d). The risk-neutral probability q weights the payoffs, which are discounted at the risk-free rate."},
    {t:"Uses and risks", tv:"Mục đích sử dụng và rủi ro", v:"Phòng ngừa rủi ro (hedging), điều chỉnh mức rủi ro, đầu cơ. Rủi ro: đòn bẩy cao, rủi ro đối tác, rủi ro hệ thống.", e:"Hedging, adjusting risk exposure, speculation. Risks: high leverage, counterparty risk, systemic risk."}
  ],
  formulas:[
    {n:"Option payoffs at expiry", nv:"Kết quả quyền chọn khi đáo hạn", f:"Call = max(0, S_T − X)      Put = max(0, X − S_T)"},
    {n:"Long call profit", nv:"Lãi lỗ vị thế mua call", f:"Profit = max(0, S_T − X) − c₀"},
    {n:"Forward price, no carry", nv:"Giá forward, không có chi phí nắm giữ", f:"F₀(T) = S₀ × (1 + r)^T"},
    {n:"Forward price with carry", nv:"Giá forward có chi phí và lợi ích nắm giữ", f:"F₀(T) = [S₀ + PV(costs) − PV(benefits)] × (1 + r)^T"},
    {n:"Value of a long forward at t", nv:"Giá trị vị thế mua forward tại t", f:"V_t = S_t − F₀(T) / (1 + r)^(T − t)"},
    {n:"Put-call parity", nv:"Ngang giá quyền chọn", f:"S₀ + p₀ = c₀ + X / (1 + r)^T"},
    {n:"Risk-neutral probability", nv:"Xác suất trung hòa rủi ro", f:"q = (1 + r − d) / (u − d)"},
    {n:"One-period binomial call value", nv:"Giá call, mô hình nhị phân", f:"c₀ = [q × c_u + (1 − q) × c_d] / (1 + r)"}
  ],
  mnem:[
    {v:"Put-call parity “S + P = C + B”: “Sữa + Phở = Cà phê + Bánh mì” (Stock + Put = Call + Bond).", e:"Put-call parity “S + P = C + B”: Stock + Put = Call + Bond."},
    {v:"Volatility tăng thì “cả nhà cùng tăng” (call và put).", e:"Higher volatility lifts the whole family: calls and puts."}
  ],
  traps:[
    {v:"Giá forward cố định suốt hợp đồng; chỉ giá trị forward thay đổi.", e:"The forward price stays fixed; only the forward value changes."},
    {v:"Thời gian đáo hạn dài hơn thường làm quyền chọn đắt hơn, nhưng put kiểu châu Âu có thể rẻ đi.", e:"Longer maturity usually raises option value, but a European put can lose value."}
  ],
  quiz:{
    q:{v:"S₀ = 50, X = 50, lãi suất phi rủi ro 5%/năm, đáo hạn 1 năm, giá call kiểu châu Âu = 6. Theo put-call parity, giá put kiểu châu Âu gần nhất với:", e:"S₀ = 50, X = 50, risk-free rate 5% a year, one year to expiry, European call = 6. By put-call parity, the European put is closest to:"},
    o:["3.62","6.00","8.38"], a:0,
    x:{v:"p₀ = c₀ + X / (1 + r)^T − S₀ = 6 + 50 / 1.05 − 50 = 6 + 47.62 − 50 = 3.62. Đáp án 8.38 đảo dấu hai số hạng cuối.", e:"p₀ = c₀ + X / (1 + r)^T − S₀ = 6 + 50 / 1.05 − 50 = 6 + 47.62 − 50 = 3.62. 8.38 flips the signs of the last two terms."}
  }
},
{
  id:"alternatives", code:"ALT", en:"Alternative Investments", vi:"Đầu tư thay thế",
  s:2, w:[6,9], old:[7,10], q:"11-16",
  big:{v:"Vốn tư nhân, bất động sản, hạ tầng, tài nguyên, quỹ phòng hộ và tài sản số: đặc điểm, cấu trúc quỹ, cách tính phí và lợi suất.", e:"Private capital, real estate, infrastructure, natural resources, hedge funds and digital assets: features, fund structures, fees and returns."},
  news:[{v:"Tỷ trọng từ 7-10% thành 6-9%.", e:"Weight moves from 7-10% to 6-9%."}],
  concepts:[
    {t:"Common features", tv:"Đặc điểm chung", v:"Thanh khoản thấp, vốn tối thiểu cao, phí cao, ít minh bạch, có thể đa dạng hóa tốt. Lợi suất dựa trên định giá thẩm định (appraisal) làm biến động trông thấp hơn thực tế.", e:"Low liquidity, high minimums, high fees, limited transparency, possible diversification benefits. Appraisal-based returns understate volatility."},
    {t:"Fund structure", tv:"Cấu trúc quỹ", v:"Quỹ hợp danh hữu hạn (LP): GP quản lý, LP góp vốn thụ động. Quỹ của các quỹ (fund of funds) thêm một lớp phí. Đồng đầu tư (co-investment) giúp LP giảm phí.", e:"Limited partnership: the GP manages, LPs invest passively. Funds of funds add a second layer of fees. Co-investment lets LPs cut fees."},
    {t:"Fees", tv:"Phí quản lý và phí thưởng", v:"Phí quản lý tính trên vốn cam kết hoặc tài sản. Phí thưởng (incentive fee) tính trên lợi nhuận. Hurdle cứng: chỉ tính trên phần vượt hurdle; hurdle mềm: tính trên toàn bộ lợi nhuận khi đã vượt. High-water mark: chỉ có phí thưởng khi vượt đỉnh cũ.", e:"Management fee on committed capital or assets. Incentive fee on profits. Hard hurdle: only on returns above the hurdle; soft hurdle: on all returns once it is cleared. High-water mark: no incentive fee until the previous peak is exceeded."},
    {t:"Distribution waterfall", tv:"Thác phân phối lợi nhuận", v:"Kiểu châu Âu (whole of fund): LP nhận lại vốn và lợi nhuận ưu tiên trên toàn quỹ trước. Kiểu Mỹ (deal by deal): GP nhận thưởng theo từng thương vụ, sớm hơn. Clawback cho phép LP đòi lại phần thưởng đã trả thừa.", e:"European (whole of fund): LPs get capital and the preferred return across the whole fund first. American (deal by deal): the GP is paid per deal, earlier. Clawback lets LPs recover overpaid incentive fees."},
    {t:"Private equity", tv:"Vốn cổ phần tư nhân", v:"Mua lại bằng đòn bẩy (LBO) và đầu tư mạo hiểm (venture capital). Thoái vốn: IPO, bán cho doanh nghiệp khác (trade sale), bán thứ cấp, xóa sổ (write-off).", e:"Leveraged buyouts and venture capital. Exits: IPO, trade sale, secondary sale, write-off."},
    {t:"Private debt", tv:"Nợ tư nhân", v:"Cho vay trực tiếp (direct lending), nợ mezzanine, nợ khó đòi (distressed debt), venture debt.", e:"Direct lending, mezzanine debt, distressed debt, venture debt."},
    {t:"Real estate", tv:"Bất động sản", v:"Đầu tư trực tiếp hoặc gián tiếp (REITs). Định giá theo thu nhập (cap rate), chi phí, hoặc so sánh giá bán.", e:"Direct or indirect (REITs). Valued by income (cap rate), cost or sales comparison."},
    {t:"Infrastructure", tv:"Hạ tầng", v:"Brownfield: tài sản đã hoạt động, dòng tiền ổn định. Greenfield: xây mới, rủi ro cao hơn.", e:"Brownfield: existing assets with steady cash flows. Greenfield: new construction, higher risk."},
    {t:"Commodities", tv:"Hàng hóa", v:"Contango: giá futures cao hơn giá giao ngay, roll yield âm cho vị thế mua. Backwardation: futures thấp hơn giao ngay, roll yield dương.", e:"Contango: futures above spot, negative roll yield for long positions. Backwardation: futures below spot, positive roll yield."},
    {t:"Hedge funds", tv:"Quỹ phòng hộ", v:"Chiến lược: equity hedge, event-driven, relative value, macro. Có thời gian khóa vốn (lockup) và yêu cầu báo trước khi rút. Chỉ số quỹ phòng hộ có thiên lệch sống sót (survivorship) và điền ngược (backfill).", e:"Strategies: equity hedge, event-driven, relative value, macro. Lockups and redemption notice periods. Hedge fund indexes suffer survivorship and backfill bias."},
    {t:"Digital assets", tv:"Tài sản số", v:"Dựa trên công nghệ sổ cái phân tán (DLT) như blockchain. Mạng có thể mở (permissionless) hoặc cần cấp quyền (permissioned).", e:"Built on distributed ledger technology such as blockchain. Networks are permissionless or permissioned."}
  ],
  formulas:[
    {n:"Capitalization rate", nv:"Tỷ suất vốn hóa", f:"Cap rate = NOI / property value      value = NOI / cap rate"},
    {n:"Net operating income", nv:"Thu nhập hoạt động ròng", f:"NOI = rental income − operating expenses   (before depreciation and financing)"},
    {n:"Commodity futures return", nv:"Lợi suất hợp đồng tương lai hàng hóa", f:"Total return = spot price return + roll return + collateral return"},
    {n:"Multiple of invested capital", nv:"Bội số vốn đầu tư", f:"MOIC = (realized value + unrealized value) / invested capital"},
    {n:"Incentive fee, net of management fee", nv:"Phí thưởng, sau phí quản lý", f:"Incentive fee = rate × (end value − beginning value − management fee)"}
  ],
  mnem:[
    {v:"“Contango: tương lai đắt, cuộn lỗ”. “Backwardation: tương lai rẻ, cuộn lời”.", e:"“Contango: dear future, roll loses”. “Backwardation: cheap future, roll gains”."},
    {v:"Waterfall: “Mỹ ăn trước, Âu chờ cả quỹ”.", e:"Waterfall: “American is paid per deal, European waits for the whole fund”."}
  ],
  traps:[
    {v:"Đọc kỹ phí thưởng tính trước hay sau phí quản lý.", e:"Check whether the incentive fee is computed before or after the management fee."},
    {v:"High-water mark: năm lỗ thì năm sau phải bù lại phần lỗ rồi mới có phí thưởng.", e:"With a high-water mark, losses must be recovered before any incentive fee is earned."}
  ],
  quiz:{
    q:{v:"Quỹ thu phí “2 và 20”. Phí quản lý tính trên giá trị đầu năm; phí thưởng tính trên lợi nhuận sau phí quản lý; không có hurdle. Đầu năm USD 100 triệu, cuối năm trước phí USD 120 triệu. Lợi suất ròng của nhà đầu tư là:", e:"A fund charges “2 and 20”. The management fee is on beginning value; the incentive fee is on profit net of the management fee; no hurdle. Beginning value USD 100m, year-end value before fees USD 120m. The investor's net return is:"},
    o:["14.4%","14.0%","16.0%"], a:0,
    x:{v:"Phí quản lý = 2% × 100 = 2. Phí thưởng = 20% × (120 − 100 − 2) = 3.6. Tổng phí 5.6. Lợi suất ròng = (120 − 5.6 − 100) / 100 = 14.4%. 14.0% là tính phí thưởng trước phí quản lý; 16.0% là quên phí quản lý.", e:"Management fee = 2% × 100 = 2. Incentive fee = 20% × (120 − 100 − 2) = 3.6. Total fees 5.6. Net return = (120 − 5.6 − 100) / 100 = 14.4%. 14.0% computes the incentive fee before the management fee; 16.0% forgets the management fee."}
  }
},
{
  id:"portfolio", code:"PC", en:"Portfolio Construction", vi:"Xây dựng danh mục đầu tư",
  s:2, w:[8,12], q:"14-22",
  big:{v:"Đánh đổi rủi ro và lợi suất, đa dạng hóa, đường biên hiệu quả, CAPM, đo lường hiệu quả danh mục, tuyên bố chính sách đầu tư (IPS) và thiên lệch hành vi.", e:"Risk-return trade-off, diversification, the efficient frontier, CAPM, performance measures, the investment policy statement and behavioural biases."},
  news:[{v:"Đổi tên từ Portfolio Management; tỷ trọng giữ 8-12%.", e:"Renamed from Portfolio Management; weight stays at 8-12%."}],
  concepts:[
    {t:"Risk aversion and utility", tv:"Ngại rủi ro và độ hữu dụng", v:"Nhà đầu tư ngại rủi ro đòi lợi suất cao hơn cho rủi ro cao hơn. Hệ số A càng lớn càng ngại rủi ro.", e:"Risk-averse investors need more return for more risk. The larger A, the more risk-averse."},
    {t:"Efficient frontier", tv:"Đường biên hiệu quả", v:"Tập danh mục có lợi suất cao nhất ở mỗi mức rủi ro. Danh mục rủi ro tối ưu là điểm đường CAL tiếp xúc với đường biên.", e:"Portfolios with the highest return at each level of risk. The optimal risky portfolio is where the CAL touches the frontier."},
    {t:"CAL and CML", tv:"Đường phân bổ vốn và đường thị trường vốn", v:"CAL kết hợp tài sản phi rủi ro với một danh mục rủi ro. CML là CAL đặc biệt dùng danh mục thị trường.", e:"The CAL combines the risk-free asset with a risky portfolio. The CML is the CAL that uses the market portfolio."},
    {t:"Systematic vs unsystematic risk", tv:"Rủi ro hệ thống và phi hệ thống", v:"Rủi ro phi hệ thống loại bỏ được bằng đa dạng hóa nên không được bù đắp. Chỉ rủi ro hệ thống (đo bằng beta) được trả lợi suất.", e:"Unsystematic risk can be diversified away and earns no reward. Only systematic risk (beta) is priced."},
    {t:"CAPM and the SML", tv:"CAPM và đường thị trường chứng khoán", v:"Lợi suất kỳ vọng = lãi suất phi rủi ro + beta × phần bù thị trường. Cổ phiếu nằm trên SML đang bị định giá thấp (undervalued).", e:"Expected return = risk-free rate + beta × market risk premium. A stock plotting above the SML is undervalued."},
    {t:"Performance measures", tv:"Thước đo hiệu quả", v:"Sharpe dùng tổng rủi ro (σ), hợp với danh mục chưa đa dạng hóa hết. Treynor và Jensen's alpha dùng beta, hợp với danh mục đã đa dạng hóa. M² đưa Sharpe về đơn vị phần trăm.", e:"Sharpe uses total risk (σ), suited to undiversified portfolios. Treynor and Jensen's alpha use beta, suited to diversified ones. M² expresses Sharpe in percentage terms."},
    {t:"Investment policy statement (IPS)", tv:"Tuyên bố chính sách đầu tư", v:"Mục tiêu: lợi suất và rủi ro. Ràng buộc: thời gian, thuế, thanh khoản, pháp lý, hoàn cảnh riêng. Khi khả năng và mức sẵn lòng chịu rủi ro mâu thuẫn, thường chọn mức thấp hơn.", e:"Objectives: return and risk. Constraints: time horizon, tax, liquidity, legal, unique circumstances. When ability and willingness to take risk conflict, usually use the lower."},
    {t:"Behavioral biases", tv:"Thiên lệch hành vi", v:"Lỗi nhận thức (cognitive) như bảo thủ, xác nhận, neo giá (anchoring), kế toán tinh thần (mental accounting) dễ sửa hơn. Thiên lệch cảm xúc (emotional) như sợ thua lỗ (loss aversion), quá tự tin, giữ hiện trạng (status quo), sở hữu (endowment), sợ hối tiếc khó sửa hơn.", e:"Cognitive errors such as conservatism, confirmation, anchoring and mental accounting are easier to correct. Emotional biases such as loss aversion, overconfidence, status quo, endowment and regret aversion are harder."}
  ],
  formulas:[
    {n:"Utility", nv:"Độ hữu dụng", f:"U = E(r) − ½ × A × σ²"},
    {n:"Beta", nv:"Beta", f:"β_i = Cov(R_i, R_m) / σ²_m = ρ × σ_i / σ_m"},
    {n:"CAPM", nv:"CAPM", f:"E(R_i) = R_f + β_i × [E(R_m) − R_f]"},
    {n:"Capital market line", nv:"Đường thị trường vốn", f:"E(R_p) = R_f + [(E(R_m) − R_f) / σ_m] × σ_p"},
    {n:"Sharpe ratio", nv:"Hệ số Sharpe", f:"Sharpe = (R_p − R_f) / σ_p"},
    {n:"Treynor ratio", nv:"Hệ số Treynor", f:"Treynor = (R_p − R_f) / β_p"},
    {n:"M-squared", nv:"M²", f:"M² = (R_p − R_f) × σ_m / σ_p − (R_m − R_f)"},
    {n:"Jensen's alpha", nv:"Alpha của Jensen", f:"α_p = R_p − [R_f + β_p × (R_m − R_f)]"}
  ],
  mnem:[
    {v:"“Sharpe đi với Sigma, Treynor đi với beTa”.", e:"“Sharpe goes with Sigma, Treynor goes with beTa”."},
    {v:"Ràng buộc IPS “TTLLU”: Time, Tax, Liquidity, Legal, Unique.", e:"IPS constraints “TTLLU”: Time, Tax, Liquidity, Legal, Unique."}
  ],
  traps:[
    {v:"Công thức hữu dụng: σ² phải cùng đơn vị với E(r), thường là số thập phân.", e:"Utility: keep σ² in the same units as E(r), usually decimals."},
    {v:"Nằm trên SML là rẻ (undervalued), dưới SML là đắt (overvalued).", e:"Above the SML means undervalued; below means overvalued."}
  ],
  quiz:{
    q:{v:"Lãi suất phi rủi ro 3%, lợi suất kỳ vọng của thị trường 9%, beta cổ phiếu 1.2. Lợi suất yêu cầu theo CAPM là:", e:"Risk-free rate 3%, expected market return 9%, stock beta 1.2. The CAPM required return is:"},
    o:["10.8%","10.2%","13.8%"], a:1,
    x:{v:"E(R) = 3% + 1.2 × (9% − 3%) = 3% + 7.2% = 10.2%. 10.8% nhân beta với cả 9%; 13.8% quên trừ lãi suất phi rủi ro trong phần bù.", e:"E(R) = 3% + 1.2 × (9% − 3%) = 3% + 7.2% = 10.2%. 10.8% multiplies beta by the full 9%; 13.8% forgets to subtract the risk-free rate inside the premium."}
  }
}
];

/* ---------- helpers ---------- */
const $ = (s, el=document) => el.querySelector(s);
function esc(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");}
function bl(o){ if(typeof o === "string") return esc(o); return `<span class="bl"><span class="vi">${esc(o.v)}</span><span class="en">${esc(o.e)}</span></span>`; }
function L(vi, en){ return `<span class="lv">${vi}</span><span class="le">${en}</span>`; }

let store = null;
try { store = window.localStorage; store.setItem("__t","1"); store.removeItem("__t"); } catch(e){ store = null; }
function load(k, d){ try{ const v = store && store.getItem(k); return v ? JSON.parse(v) : d; }catch(e){ return d; } }
function save(k, v){ try{ store && store.setItem(k, JSON.stringify(v)); }catch(e){} }

let lang = load("cfa1-lang", "bi");
let done = new Set(load("cfa1-done", []));

/* ---------- language ---------- */
function setLang(l){
  lang = l; save("cfa1-lang", l);
  document.body.classList.remove("mode-bi","mode-vi","mode-en");
  document.body.classList.add("mode-" + l);
  document.documentElement.lang = l === "en" ? "en" : "vi";
  ["bi","vi","en"].forEach(k => $("#lang-"+k).setAttribute("aria-pressed", String(k === l)));
  $("#q").placeholder = l === "en" ? "Search concepts, formulas…" : "Tìm khái niệm, công thức…";
  renderCountdown();
}
document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => setLang(b.dataset.lang)));

function renderCountdown(){
  const now = new Date(); const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const d = Math.round((EXAM_DATE - today) / 86400000);
  const el = $("#countdown");
  if(d > 0) el.innerHTML = L(`Còn ${d} ngày đến 25/2/2027`, `${d} days to 25 Feb 2027`);
  else if(d === 0) el.innerHTML = L("Hôm nay là ngày thi", "Exam day");
  else el.innerHTML = L("Kỳ thi đã qua", "Exam window passed");
}

/* ---------- sidebar ---------- */
function renderSide(current){
  const s1 = TOPICS.filter(t => t.s === 1), s2 = TOPICS.filter(t => t.s === 2);
  const item = t => `<button type="button" class="navbtn" data-go="${t.id}" ${current===t.id?'aria-current="page"':''}>
      <span class="code">${t.code}</span>
      <span class="nmwrap"><span class="lv">${esc(t.vi)}</span><span class="le">${esc(t.en)}</span><br><span class="w">${t.w[0]}-${t.w[1]}%${t.isNew?' · 2027':''}</span></span>
      <span class="tick" aria-label="${done.has(t.id)?'Đã ôn':''}">${done.has(t.id)?'✓':''}</span>
    </button>`;
  const n = done.size, pct = Math.round(n/TOPICS.length*100);
  $("#side").innerHTML = `
    <button type="button" class="navbtn" data-go="overview" ${current==="overview"?'aria-current="page"':''}><span class="code">⌂</span><span>${L("Tổng quan","Overview")}</span><span></span></button>
    <div class="progress num">${L(`Đã ôn ${n}/10 môn`, `Reviewed ${n}/10 topics`)}<div class="track"><div class="fill" data-w="${pct}%"></div></div></div>
    <div class="glabel">${L("Buổi 1","Session 1")}</div>${s1.map(item).join("")}
    <div class="glabel">${L("Buổi 2","Session 2")}</div>${s2.map(item).join("")}
    <div class="glabel">${L("Ôn tổng","Review")}</div>
    <button type="button" class="navbtn" data-go="formulas" ${current==="formulas"?'aria-current="page"':''}><span class="code">f(x)</span><span>${L("Bảng công thức","Formula sheet")}</span><span></span></button>`;
  document.querySelectorAll("#side [data-go]").forEach(b => b.addEventListener("click", () => go(b.dataset.go)));
}

/* ---------- views ---------- */
function weightChart(){
  const max = 20, pos = v => (v/max*100) + "%";
  const ticks = [0,5,10,15,20];
  const row = t => `<div class="crow">
      <button type="button" data-go="${t.id}"><span class="nm"><span class="code-chip">${t.code}</span> ${esc(t.en)}</span><span class="muted lv" data-s="s19">${esc(t.vi)}</span></button>
      <div class="track2" aria-hidden="true">${ticks.map(x=>`<span class="grid" data-l="${pos(x)}"></span>`).join("")}
        ${t.old?`<span class="old" data-l="${pos(t.old[0])}" data-w="calc(${pos(t.old[1]-t.old[0])})"></span>`:""}
        <span class="rng${t.isNew?' new':''}" data-l="${pos(t.w[0])}" data-w="calc(${pos(t.w[1]-t.w[0])})"></span></div>
      <span class="val num">${t.w[0]}-${t.w[1]}%</span></div>`;
  const axis = `<div class="axis"><span></span><div class="ticks">${ticks.map(x=>`<span data-l="${pos(x)}">${x}%</span>`).join("")}</div><span></span></div>`;
  return `<div class="chart" role="group" aria-label="Tỷ trọng các môn CFA Level I 2027">
    <div class="sess">${L("Buổi 1 · 90 câu · 135 phút","Session 1 · 90 questions · 135 min")}</div>${TOPICS.filter(t=>t.s===1).map(row).join("")}
    <div class="sess">${L("Buổi 2 · 90 câu · 135 phút","Session 2 · 90 questions · 135 min")}</div>${TOPICS.filter(t=>t.s===2).map(row).join("")}
    ${axis}
    <div class="legend"><span><i class="ot-sw-1"></i>${L("Tỷ trọng 2027","2027 weight")}</span><span><i class="ot-sw-2"></i>${L("Môn có nội dung mới 2027","Topic with new 2027 content")}</span><span><i class="ot-sw-cu"></i>${L("Tỷ trọng 2026 (khi khác)","2026 weight (where different)")}</span></div>
  </div>`;
}

function viewOverview(){
  return `
  <h2 class="ot-tieu-de">${L("Hệ thống kiến thức CFA Level I","CFA Level I knowledge map")}</h2>
  <p class="ot-lead">${bl({v:"10 môn, 180 câu, chia 2 buổi. Chương trình 2027 áp dụng từ đợt thi tháng 2/2027. Chọn một môn ở cột trái để xem khái niệm chính, công thức, mẹo nhớ và câu tự kiểm tra.", e:"Ten topics, 180 questions, two sessions. The 2027 curriculum applies from the February 2027 window. Pick a topic on the left for key concepts, formulas, memory tricks and a self-check question."})}</p>
  <div class="ot-os">
    <div class="ot-o"><div class="big num">180</div><div class="lbl">${L("câu trắc nghiệm, 3 lựa chọn","multiple-choice questions, 3 options")}</div></div>
    <div class="ot-o"><div class="big num">2 × 135</div><div class="lbl">${L("phút, mỗi buổi 90 câu","minutes, 90 questions per session")}</div></div>
    <div class="ot-o"><div class="big num">~90 s</div><div class="lbl">${L("cho mỗi câu","per question")}</div></div>
    <div class="ot-o"><div class="big num">0</div><div class="lbl">${L("điểm trừ khi sai: trả lời hết","penalty for wrong answers: answer all")}</div></div>
  </div>
  <h2>${L("Tỷ trọng các môn","Topic weights")}</h2>
  ${weightChart()}
  <div class="newbox">
    <h3>${L("Điểm mới 2027","New in 2027")}</h3>
    <ul>
      <li>${bl({v:"Quantitative Methods tăng lên 11-14%: thêm mô phỏng, tối ưu hóa danh mục, và module về khoa học dữ liệu, AI, LLMs.", e:"Quantitative Methods rises to 11-14%: more simulation, portfolio optimization, and a module on data science, AI and LLMs."})}</li>
      <li>${bl({v:"Equities cập nhật mạnh: dự phóng báo cáo tài chính, phân tích kịch bản, báo cáo phân tích, chi phí vốn chủ sở hữu.", e:"Equities substantially updated: financial statement forecasting, scenarios, research reports, cost of equity."})}</li>
      <li>${bl({v:"Ethics giảm còn 10-15%, mỗi Standard thành một module riêng.", e:"Ethics falls to 10-15%, with one module per Standard."})}</li>
      <li>${bl({v:"Bốn môn đổi tên: Corporate Finance, Equities, Derivatives and Risk Management, Portfolio Construction.", e:"Four topics renamed: Corporate Finance, Equities, Derivatives and Risk Management, Portfolio Construction."})}</li>
    </ul>
  </div>
  <h2>${L("Các môn nối với nhau thế nào","How the topics connect")}</h2>
  <ul class="links">
    <li>${bl({v:"Quantitative Methods là nền: TVM dùng cho định giá trái phiếu và cổ phiếu; thống kê và hiệp phương sai dùng cho Portfolio Construction.", e:"Quantitative Methods is the base: TVM drives bond and stock valuation; statistics and covariance feed Portfolio Construction."})}</li>
    <li>${bl({v:"Financial Statement Analysis cấp số liệu cho Equities (dự phóng, hệ số định giá) và Corporate Finance (dòng tiền dự án, cấu trúc vốn).", e:"Financial Statement Analysis feeds Equities (forecasts, multiples) and Corporate Finance (project cash flows, capital structure)."})}</li>
    <li>${bl({v:"CAPM xuất hiện ở cả Portfolio Construction, Equities (chi phí vốn chủ sở hữu) và Corporate Finance (WACC).", e:"CAPM appears in Portfolio Construction, Equities (cost of equity) and Corporate Finance (WACC)."})}</li>
    <li>${bl({v:"Nguyên tắc không chênh lệch giá (no-arbitrage) nối Fixed Income (spot, forward) với Derivatives.", e:"No-arbitrage links Fixed Income (spot and forward rates) with Derivatives."})}</li>
  </ul>
  ${footer()}`;
}

function quizHTML(t){
  const qz = t.quiz, letters = ["A","B","C"];
  return `<div class="quiz" id="quiz-${t.id}">
    <div class="q">${bl(qz.q)}</div>
    <div class="opts">${qz.o.map((o,i)=>`<button type="button" class="opt" data-i="${i}"><span class="lt">${letters[i]}</span><span>${bl(o)}</span></button>`).join("")}</div>
    <div class="explain" hidden></div>
  </div>`;
}

function viewTopic(t){
  const idx = TOPICS.indexOf(t), prev = TOPICS[idx-1], next = TOPICS[idx+1];
  const isDone = done.has(t.id);
  return `
  <div class="code-chip">${t.code} · ${L("Buổi","Session")} ${t.s}</div>
  <h2 class="ot-tieu-de">${esc(t.en)}</h2>
  <div class="muted lv" data-s="s20">${esc(t.vi)}</div>
  <div class="ot-meta">
    <span class="chip num">${t.w[0]}-${t.w[1]}%</span>
    <span class="chip num">≈ ${t.q} ${L("câu","questions")}</span>
    ${t.isNew?`<span class="chip new">${L("Mới 2027","New 2027")}</span>`:""}
    <button type="button" class="btn btn-quiet ${isDone?'on':''}" id="donebtn" aria-pressed="${isDone}">${isDone?'✓ ':''}${isDone?L("Đã ôn","Reviewed"):L("Đánh dấu đã ôn","Mark as reviewed")}</button>
  </div>
  <p class="ot-lead">${bl(t.big)}</p>
  ${t.news?`<div class="newbox"><h3>${L("Điểm mới 2027","New in 2027")}</h3><ul>${t.news.map(n=>`<li>${bl(n)}</li>`).join("")}</ul></div>`:""}

  <h2>${L("Khái niệm chính","Key concepts")} <span class="muted num" data-s="s21">${t.concepts.length}</span></h2>
  <div class="cards">${t.concepts.map(c=>`<div class="card">
      <h3><span>${esc(c.t)}</span>${c.n?`<span class="chip new">2027</span>`:""}</h3>
      <div class="tv lv">${esc(c.tv)}</div>
      <p>${bl({v:c.v,e:c.e})}</p></div>`).join("")}</div>

  ${t.rules?`<h2>${L("Quy tắc nhanh","Quick rules")}</h2><ul class="tlist ru">${t.rules.map(r=>`<li>${bl(r)}</li>`).join("")}</ul>`:""}
  ${t.formulas?`<h2>${L("Công thức","Formulas")} <span class="muted num" data-s="s21">${t.formulas.length}</span></h2>
  <div class="flist">${t.formulas.map(f=>`<div class="frow"><div class="fn">${bl({v:f.nv,e:f.n})}</div><div class="f">${esc(f.f)}</div></div>`).join("")}</div>`:""}

  <h2>${L("Mẹo nhớ","Memory tricks")}</h2>
  <ul class="tlist mn">${t.mnem.map(m=>`<li>${bl(m)}</li>`).join("")}</ul>

  <h2>${L("Bẫy hay gặp","Common traps")}</h2>
  <ul class="tlist tr">${t.traps.map(m=>`<li>${bl(m)}</li>`).join("")}</ul>

  <h2>${L("Tự kiểm tra","Self-check")}</h2>
  ${quizHTML(t)}

  <div class="ot-pager">
    ${prev?`<button type="button" class="btn btn-quiet" data-go="${prev.id}">← ${esc(prev.en)}</button>`:`<button type="button" class="btn btn-quiet" data-go="overview">← ${L("Tổng quan","Overview")}</button>`}
    ${next?`<button type="button" class="btn btn-quiet" data-go="${next.id}">${esc(next.en)} →</button>`:`<button type="button" class="btn btn-quiet" data-go="formulas">${L("Bảng công thức","Formula sheet")} →</button>`}
  </div>
  ${footer()}`;
}

function viewFormulas(){
  return `
  <h2 class="ot-tieu-de">${L("Bảng công thức","Formula sheet")}</h2>
  <p class="ot-lead">${bl({v:"Toàn bộ công thức trên trang, xếp theo môn. Ethics không có công thức nên dùng quy tắc nhanh.", e:"Every formula on this page, by topic. Ethics has no formulas, so its quick rules are listed instead."})}</p>
  ${TOPICS.map(t=>`<div class="ftopic"><h3><button type="button" class="btn btn-quiet" data-go="${t.id}"><span class="code-chip">${t.code}</span> ${esc(t.en)}</button></h3>
    ${t.formulas?`<div class="flist">${t.formulas.map(f=>`<div class="frow"><div class="fn">${bl({v:f.nv,e:f.n})}</div><div class="f">${esc(f.f)}</div></div>`).join("")}</div>`
      :`<ul class="tlist ru">${t.rules.map(r=>`<li>${bl(r)}</li>`).join("")}</ul>`}</div>`).join("")}
  ${footer()}`;
}

function viewSearch(q){
  const s = q.toLowerCase().trim();
  const hits = [];
  TOPICS.forEach(t=>{
    t.concepts.forEach(c=>{ if((c.t+" "+c.tv+" "+c.v+" "+c.e).toLowerCase().includes(s)) hits.push({t, kind:"c", title:c.t, sub:c.tv}); });
    (t.formulas||[]).forEach(f=>{ if((f.n+" "+f.nv+" "+f.f).toLowerCase().includes(s)) hits.push({t, kind:"f", title:f.n, sub:f.f}); });
  });
  return `<h2 class="ot-tieu-de">${L("Kết quả tìm kiếm","Search results")}</h2>
    <p class="ot-lead muted">${L(`${hits.length} kết quả cho “${esc(q)}”`, `${hits.length} results for “${esc(q)}”`)}</p>
    <div data-s="s22">${hits.length?hits.map(h=>`<button type="button" class="result" data-go="${h.t.id}">
      <span class="src">${h.t.code} · ${h.kind==="c"?L("Khái niệm","Concept"):L("Công thức","Formula")}</span><br>
      <b>${esc(h.title)}</b><br><span class="muted ${h.kind==="f"?"mono":""}" data-s="s23">${esc(h.sub)}</span></button>`).join("")
      : `<p>${L("Không tìm thấy. Thử từ tiếng Anh, ví dụ “duration” hoặc “WACC”.","Nothing found. Try an English term such as “duration” or “WACC”.")}</p>`}</div>`;
}

function footer(){
  return `<div class="foot">
    <div>${L("Trang tóm tắt để tự ôn, không phải tài liệu của CFA Institute. Đối chiếu với LES 2027 trước khi học thuộc.","A self-study summary, not a CFA Institute publication. Check it against the 2027 LES before memorising.")}</div>
    <ul>
      <li><a href="https://www.cfainstitute.org/programs/cfa-program/candidate-resources/level-i-exam">CFA Institute: CFA Program Level I exam</a></li>
      <li><a href="https://www.cfainstitute.org/sites/default/files/curriculum-update-2027.pdf">CFA Institute: 2027 curriculum update (PDF)</a></li>
      <li><a href="https://www.cfainstitute.org/about/press-room/2026/cfa-institute-announces-updates-to-cfa-program-curriculum">CFA Institute: updates to the CFA Program curriculum (2026)</a></li>
      <li><a href="https://www.learnsignal.com/blog/cfa-level-1-2027-weight-changes/">Learnsignal: 2026 vs 2027 Level I weights</a></li>
    </ul>
  </div>`;
}

/* ---------- router ---------- */
const view = $("#view");
function go(id){ if(location.hash !== "#"+id){ location.hash = id; } else { route(); } }
function route(){
  const q = $("#q").value.trim();
  const id = (location.hash || "#overview").slice(1);
  const t = TOPICS.find(x => x.id === id);
  let cur = "overview";
  if(q.length >= 2){ view.innerHTML = viewSearch(q); cur = ""; }
  else if(t){ view.innerHTML = viewTopic(t); cur = t.id; }
  else if(id === "formulas"){ view.innerHTML = viewFormulas(); cur = "formulas"; }
  else { view.innerHTML = viewOverview(); }
  renderSide(cur);
  bindView(t);
}
function bindView(t){
  view.querySelectorAll("[data-go]").forEach(b => b.addEventListener("click", () => { $("#q").value = ""; go(b.dataset.go); window.scrollTo(0,0); }));
  const db = $("#donebtn");
  if(db && t){ db.addEventListener("click", () => { done.has(t.id) ? done.delete(t.id) : done.add(t.id); save("cfa1-done", [...done]); route(); }); }
  if(t){
    const box = $("#quiz-"+t.id);
    box.querySelectorAll(".opt").forEach(b => b.addEventListener("click", () => {
      const i = +b.dataset.i, a = t.quiz.a;
      box.querySelectorAll(".opt").forEach((x,k) => { x.disabled = true; if(k===a) x.classList.add("right"); });
      if(i !== a) b.classList.add("wrong");
      const ex = box.querySelector(".explain");
      ex.hidden = false;
      ex.innerHTML = `<b>${i===a ? L("Chính xác.","Correct.") : L("Chưa đúng.","Not quite.")}</b>${bl(t.quiz.x)}`;
    }));
  }
}
window.addEventListener("hashchange", () => { route(); window.scrollTo(0,0); });
$("#q").addEventListener("input", route);

setLang(lang);
route();

/* Trang dùng CSP không cho style nội dòng: vị trí, độ rộng tính lúc chạy nằm ở data-l, data-w và được gán bằng
   JavaScript (CSSOM được phép) mỗi khi khung vẽ lại. */
(function(){
  function apply(root){ root.querySelectorAll('[data-l],[data-w]').forEach(function(el){ if (el.dataset.l) el.style.left = el.dataset.l; if (el.dataset.w) el.style.width = el.dataset.w; }); }
  apply(document);
  new MutationObserver(function(){ apply(document); }).observe(document.body, {childList:true, subtree:true});
})();
