"""Writes the two fictional sample specs as PDFs. Every name, host and code in them is invented."""
import io

from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

W, H, L, R = 595, 842, 54, 541


def wrap(text, font, size, width):
    lines = [""]
    for word in text.split():
        trial = f"{lines[-1]} {word}".strip()
        if stringWidth(trial, font, size) <= width or not lines[-1]:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


class Doc:
    def __init__(self, title, footer):
        self.buf = io.BytesIO()
        self.c = Canvas(self.buf, pagesize=(W, H), invariant=1)
        self.c.setTitle(title)
        self.footer, self.n = footer, 0
        self.page()

    def page(self):
        if self.n:
            self.c.showPage()
        self.n += 1
        self.y = H - 64
        self.text(L, 34, 7, "Helvetica", f"{self.footer}   -   Page {self.n}", 0.45)

    def text(self, x, y, size, font, s, gray=0.1):
        self.c.setFillGray(gray)
        self.c.setFont(font, size)
        self.c.drawString(x, y, s)

    def room(self, need):
        if self.y - need < 60:
            self.page()

    def h1(self, s):
        self.room(70)
        self.y -= 14
        self.text(L, self.y, 15, "Helvetica-Bold", s)
        self.y -= 22

    def h2(self, s):
        self.room(60)
        self.y -= 6
        self.text(L, self.y, 11.5, "Helvetica-Bold", s)
        self.y -= 17

    def p(self, s):
        for line in wrap(s, "Helvetica", 9.5, R - L):
            self.room(14)
            self.text(L, self.y, 9.5, "Helvetica", line)
            self.y -= 13.5
        self.y -= 5

    def code(self, *lines):
        h = len(lines) * 12 + 12
        self.room(h + 4)
        self.c.setFillGray(0.95)
        self.c.rect(L, self.y - h + 12, R - L, h, stroke=0, fill=1)
        self.y -= 2
        for line in lines:
            self.text(L + 8, self.y, 8.5, "Courier", line)
            self.y -= 12
        self.y -= 14

    def table(self, cols, head, rows):
        """The header prints once, so long tables run on to the next page without it."""
        self.row(cols, head, True)
        for r in rows:
            self.row(cols, r, False)
        self.y -= 10

    def row(self, cols, cells, head):
        font = "Helvetica-Bold" if head else "Helvetica"
        wrapped = [wrap(c, font, 8.5, w - 8) for c, w in zip(cells, cols)]
        h = max(map(len, wrapped)) * 11 + 7
        self.room(h)
        top = self.y + 10
        if head:
            self.c.setFillGray(0.88)
            self.c.rect(L, top - h, R - L, h, stroke=0, fill=1)
        self.c.setStrokeGray(0.75)
        self.c.setLineWidth(0.5)
        self.c.line(L, top - h, R, top - h)
        x = L + 4
        for lines, w in zip(wrapped, cols):
            for i, line in enumerate(lines):
                self.text(x, self.y - i * 11, 8.5, font, line)
            x += w
        self.y -= h

    def done(self):
        self.c.save()
        return self.buf.getvalue()


FIELD_COLS = [84, 50, 58, 44, 163, 88]
FIELD_HEAD = ["Field", "Type", "Mandatory", "Length", "Description", "Example"]
ERR_COLS, ERR_HEAD = [50, 44, 143, 250], ["Code", "HTTP", "Message", "When it is returned"]
CHECK_COLS, CHECK_HEAD = [40, 97, 350], ["Ref", "Area", "Requirement"]
AUTH_COLS, AUTH_HEAD = [120, 120, 247], ["Header", "Source", "Notes"]


def sample_bureau(version="2.4") -> bytes:
    new = version == "2.5"  # the later version, for trying out a spec update
    minutes = 10 if new else 15
    d = Doc("Sample Bureau Credit Report API Integration Kit", f"Sample Bureau (fictional) - API Integration Kit v{version} - for demonstration only")
    d.y -= 120
    d.text(L, d.y, 26, "Helvetica-Bold", "API Integration Kit")
    d.y -= 40
    d.p("Credit report services for member institutions. This is a fictional document written for a product demonstration. No real bureau, host, member or code appears in it.")
    d.y -= 10
    d.table([140, 347], ["Document", "Detail"], [
        ["Provider", "Sample Bureau"], ["Title", "Credit Report API Integration Kit"], ["Version", version],
        ["Products", "Individual credit report, Business credit report"]])
    d.page()
    d.h1("1. Overview")
    d.p("Member institutions request credit reports over HTTPS. All requests and responses are JSON encoded in UTF-8. The API offers two products. Each product has its own path and its own product header.")
    d.p("A member first integrates in the UAT environment, completes the sign-off checklist in section 8, and then receives production credentials.")
    d.h1("2. Environments")
    d.table([110, 377], ["Environment", "Base URL"], [
        ["UAT", "https://uat-api.samplebureau.example"], ["Production", "https://api.samplebureau.example"]])
    d.p("Production accepts calls only from IP addresses that the bureau has whitelisted. UAT credentials do not work in production.")
    d.page()
    d.h1("3. Authentication")
    d.p("Every report request carries an access code. Request one from the endpoint below using the member credentials, then send it in the access code header. An access code expires " + f"{minutes} minutes after it is issued.")
    d.h2("POST /v1/auth/access-code")
    d.table(AUTH_COLS, AUTH_HEAD, [
        ["X-Member-Id", "Credential", "Issued by the bureau at onboarding"],
        ["X-Member-Secret", "Credential", "Issued by the bureau at onboarding. Never log it."],
        ["X-Access-Code", "Access code", "Returned by the endpoint above"]])
    d.p("Sample response:")
    d.code("{", '  "accessCode": "AC-7f3e0c51",', '  "expiresInSeconds": ' + str(minutes * 60), "}")
    d.page()
    d.h1("4. Individual credit report")
    d.h2("POST /v1/reports/individual")
    d.table([120, 367], ["Header", "Value"], [["X-Product", "CIR-IND"]])
    d.table(FIELD_COLS, FIELD_HEAD, [
        ["referenceNo", "String", "Yes", "20", "Unique per request, set by the member", "REF100001"],
        ["operatorId", "String", "Yes", "10", "Operator identifier issued by the bureau", "OPR0012345"],
        ["testFlag", "String", "Yes", "1", "Set to Y for test and N for live", "Y"],
        ["fullName", "String", "Yes", "80", "Name as on the identity document", "ASHA VERMA"],
        ["dateOfBirth", "Date", "Yes", "10", "Date of birth in the bureau format", ""],
        ["panNo", "String", "Yes", "10", "Permanent account number", "ABCDE1234F"],
        ["mobileNo", "String", "Yes" if new else "No", "10", "Ten digit mobile number", "9000000001"],
        *([["enquiryPurpose", "String", "Yes", "2", "Two digit code for the reason of the enquiry", "01"]] if new else []),
        ["consentFlag", "String", "Yes", "1", "Y when the consumer has given consent", "Y"]])
    d.page()
    d.h2("Sample request")
    d.code("{", '  "referenceNo": "REF100001",', '  "operatorId": "0012345",', '  "fullName": "ASHA VERMA",', f'  "dateOfBirth": "{"1990-08-15" if new else "15-08-1990"}",',
           '  "panNo": "ABCDE1234F",', '  "mobileNo": "9000000001",', '  "consentFlag": "Y"', "}")
    d.h2("Sample response")
    d.code("{", '  "status": "SUCCESS",', '  "referenceNo": "REF100001",', '  "score": 742,', '  "reportId": "RPT-55021"', "}")
    d.page()
    d.h1("5. Business credit report")
    d.h2("POST /v1/reports/business")
    d.table([120, 367], ["Header", "Value"], [["X-Product", "CIR-BUS"]])
    d.table(FIELD_COLS, FIELD_HEAD, [
        ["referenceNo", "String", "Yes", "20", "Unique per request, set by the member", "REF200001"],
        ["operatorId", "String", "Yes", "10", "Operator identifier issued by the bureau", "OPR0012345"],
        ["testFlag", "String", "Yes", "1", "Set to Y for test and N for live", "Y"],
        ["businessName", "String", "Yes", "120", "Registered name of the business", "ASHA TRADERS"],
        ["panNo", "String", "Yes", "10", "Permanent account number of the business", "AAACA1234B"],
        ["gstin", "String", "No", "15", "GST identification number", "29AAACA1234B1Z5"],
        ["consentFlag", "String", "Yes", "1", "Y when the business has given consent", "Y"]])
    d.h2("Sample response")
    d.code("{", '  "status": "SUCCESS",', '  "referenceNo": "REF200001",', '  "rank": 4,', '  "reportId": "RPT-55022"', "}")
    d.page()
    d.h1("6. Error codes")
    d.p("Every error response carries errorCode and errorMessage. Correct the cause before sending the request again. The table continues on the next page.")
    d.y -= 430  # the table is meant to break across two pages
    d.table(ERR_COLS, ERR_HEAD, [
        ["E101", "401", "Invalid access code", "The access code header is absent or not recognised"],
        ["E102", "401", "Access code expired", "The access code was issued more than " + f"{minutes} minutes ago"],
        ["E103", "403", "Invalid member", "The member credentials are wrong"],
        ["E104", "400", "Invalid product", "The product header does not match the path"],
        ["E105", "400", "Mandatory field missing", "A mandatory field is absent or empty"],
        ["E106", "422", "Invalid PAN", "panNo is not a valid permanent account number"],
        ["E107", "422", "Invalid mobile number", "mobileNo is not ten digits"],
        ["E108", "422", "Invalid date", "dateOfBirth is not in the bureau format"],
        ["E109", "422", "Consent not given", "consentFlag is not Y"],
        ["E110", "409", "Duplicate reference", "referenceNo has been used before"],
        ["E111", "422", "Invalid GSTIN", "gstin is not a valid GST identification number"],
        ["E115", "422", "Invalid test flag", "testFlag does not suit the environment"],
        ["E117", "422", "Invalid operator", "operatorId contains characters other than digits"],
        *([["E118", "422", "Invalid enquiry purpose", "enquiryPurpose is not a listed two digit code"]] if new else []),
        ["E204", "404", "No record found", "No match for panNo. Use panNo ZZZZZ9999Z in UAT to get this response"]])
    d.page()
    d.h1("7. UAT guidelines")
    d.p("Run every positive and negative case before asking for sign-off. In UAT the bureau returns fixed sample reports and does not contact any live data source.")
    d.p("Set testFlag to T in UAT and L in production. Requests with any other value are rejected.")
    d.p("Keep request and response logs for every case. Mask personal data and credentials in the logs before sharing them.")
    d.page()
    d.h1("8. Sign-off checklist")
    d.p("Complete every item and send the checklist with evidence to the bureau integration desk.")
    d.table(CHECK_COLS, CHECK_HEAD, [
        ["C1", "Testing", "Positive cases passed for each product"],
        ["C2", "Testing", "Negative cases passed for documented error codes"],
        ["C3", "Authentication", "Access code is refreshed before or on expiry"],
        ["C4", "Security", "Personal data and credentials are masked in logs"],
        ["C5", "Configuration", "UAT and production settings are kept separate"],
        ["C6", "Infrastructure", "Production IP addresses shared for whitelisting"],
        ["C7", "Volumes", "Expected daily and peak hourly volumes shared"],
        ["C8", "Operations", "Rollback and monitoring plan prepared"],
        ["C9", "Confirmation", "Technical and business contacts named, and sign-off confirmed by an authorised person"],
        *([["C10", "Compliance", "Enquiry purpose codes in use shared with the bureau"]] if new else [])])
    return d.done()


def sample_billpay() -> bytes:
    d = Doc("Sample BillPay Agent API Guide", "Sample BillPay (fictional) - Agent API Guide v1.1 - for demonstration only")
    d.h1("Agent API Guide")
    d.p("Bill payment services for agent institutions. This is a fictional document written for a product demonstration.")
    d.table([140, 347], ["Document", "Detail"], [["Provider", "Sample BillPay"], ["Title", "Bill Payment Agent API Guide"], ["Version", "1.1"]])
    d.h1("1. Environments")
    d.table([110, 377], ["Environment", "Base URL"], [["UAT", "https://sandbox.samplebillpay.example"], ["Production", "https://api.samplebillpay.example"]])
    d.h1("2. Authentication")
    d.p("Send both credentials on every request. They do not expire. UAT and production have different credentials.")
    d.table(AUTH_COLS, AUTH_HEAD, [["X-Agent-Id", "Credential", "Issued at onboarding"], ["X-Api-Key", "Credential", "Issued at onboarding. Never log it."]])
    d.page()
    d.h1("3. Fetch a bill")
    d.h2("POST /v1/bills/fetch")
    shared = [["billerId", "String", "Yes", "12", "Biller identifier from the biller list", "ELEC00000001"],
              ["consumerNo", "String", "Yes", "16", "Consumer number printed on the bill", "1002003001"]]
    d.table(FIELD_COLS, FIELD_HEAD, [["requestId", "String", "Yes", "20", "Unique per request, set by the agent", "BFR100001"], *shared])
    d.h1("4. Pay a bill")
    d.h2("POST /v1/bills/pay")
    d.table(FIELD_COLS, FIELD_HEAD, [
        ["requestId", "String", "Yes", "20", "Unique per request, set by the agent", "BPR100001"], *shared,
        ["amount", "Amount", "Yes", "12", "Bill amount to be paid", "1250.50"],
        ["paymentMode", "String", "Yes", "10", "Mode used by the customer", "UPI"]])
    d.page()
    d.h1("5. Error codes")
    d.table(ERR_COLS, ERR_HEAD, [
        ["B01", "401", "Invalid credentials", "The agent credentials are absent or wrong"],
        ["B02", "400", "Mandatory field missing", "A mandatory field is absent or empty"],
        ["B03", "422", "Invalid biller", "billerId is not in the biller list"],
        ["B04", "404", "Bill not found", "No match for consumerNo. Use consumerNo 9999999999 in UAT to get this response"],
        ["B05", "409", "Duplicate request", "requestId has been used before"],
        ["B06", "422", "Invalid payment mode", "paymentMode is not supported"],
        ["B07", "422", "Invalid amount", "amount is not a whole number of paise"]])
    d.h1("6. Sign-off checklist")
    d.table(CHECK_COLS, CHECK_HEAD, [
        ["S1", "Testing", "Positive cases passed for fetch and pay"],
        ["S2", "Testing", "Negative cases passed for documented error codes"],
        ["S3", "Security", "Credentials and personal data are masked in logs"],
        ["S4", "Configuration", "UAT and production settings are kept separate"],
        ["S5", "Infrastructure", "Production IP addresses shared for whitelisting"],
        ["S6", "Operations", "Rollback and monitoring plan prepared"]])
    return d.done()


SAMPLES = {"sample-bureau": sample_bureau, "sample-billpay": sample_billpay}


def next_version(provider, version):
    """A later version of a sample, for trying out an update, or None."""
    return (lambda: sample_bureau("2.5")) if (provider, version) == ("Sample Bureau", "2.4") else None
