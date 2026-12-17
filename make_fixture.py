"""Stand-in for the real QA Audit workbook, ONLY to exercise lookup_precedent.py and verify_citations.py.
Rows are reconstructed from examples quoted in the skill's own reference files. Not real audit data."""
import openpyxl
wb=openpyxl.Workbook(); ws=wb.active; ws.title="Audit Log"
ws.append(["Row ID","Source Sheet","Review Date","Vertical","B2C Product Line","Product / Model Family","Specific SKU","Channel","Review Round","Stakeholder","Feedback Excerpt","Flagged Original","Suggested Fix","Issue Category","Split Type","Automatable","Caused Another Round","Notes"])
F="FIXTURE (not a real reviewer)"; N="TEST FIXTURE: reconstructed from examples quoted in the skill's reference files, not real audit data"
rows=[
("Change the Brain v1 Copy_Lytho Review","Education","","Slot-in PC","","Email","V1","Should be Edtech no capital T","EdTech","Edtech","OTHER"),
("Change the Brain v1 Copy_Lytho Review","Education","","Slot-in PC","","Email","V1","All emails need a preview line","(no preview line)","Add a preview line to every email","FMT-MISSING"),
("CDEG3 Campaign - Emails & Web Ads v1 Copy (Reviewed)","Education","","CDE G3","CDE G3","Email","V1","we had decided not to use 'Zero-OS'","Zero-OS","OS-Free","OTHER"),
("CDEG3 Campaign - Emails & Web Ads Copy V2 (Returned)","Education","","CDE G3","CDE G3","Ad","V2","Headline is 32 characters, Google's max is 30","CDEG3 OS-Free Commercial Display","Shorten to 30 characters or fewer","FMT-CHARLIMIT"),
("EDU CDEG3 Campaign - Sell Sheet Copy (Reviewed)","Education","","CDE G3","CDE G3","Sell Sheet","V1","Going forward: bold bullet heading followed by a colon, not a dash","Feature heading - description","Feature heading: description","PROC-CONSIST"),
("EDU CDEG3 Campaign - Sell Sheet Copy (Reviewed)","Education","","WPD-900","WPD-900","Sell Sheet","V1","Use the official category name","wireless screen casting kit","Wireless Presentation System","ACC-SPECS"),
("CDE_G3_WPD900_Campaign_VSA V1 Review","Enterprise","","CDE G3","CDE G3","Email","V1","This implies our CDE/IFP/LED lines, which do have an OS, are a security risk","aren't just screens, they're computers","Remove the comparison; state the G3 benefit without implying other lines are less secure","BRAND-SELFDEPRECATE"),
("LDS136-152 (BUS) V1 VSA Feedback","Enterprise","","dvLED","LDS136-152","Sell Sheet","V1","Do not name the competitor","(named competitor)","other brands","ACC-CLAIMS"),
("dvLED V1 Feedback","Enterprise","","dvLED","","Email","V1","This training session date will already have passed by the time the email goes out","July training session","Remove the specific date from nurture content","TIME-STALE"),
("Copy for Review- GMA- Environment Campaign V1 VSA Feedback","Enterprise","","","","Sell Sheet","V1","This asset is for business environments, not higher ed","auditoriums","training rooms","AUD-SCOPE"),
("Q3 EDU Change the Brain Campaign v2 copy (Reviewed)","Education","","Slot-in PC","","Email","V2","It is not an 'add', it is to swap out.","add a slot-in PC","swap out the slot-in PC","ACC-MECH"),
("Q3 EDU Change the Brain Campaign v2 copy (Reviewed)","Education","","Slot-in PC","","Email","V2","We are not trying to convince them buying a OPS slot-in PC is better... I actually would prefer the school district to buy new panel","(slot-in PC positioned as better than a new panel)","Reframe so the new panel stays the preferred purchase","STRAT-PRIORITY"),
("SYW_ColorPro_Copy_Final Feedback","B2C","Creatives","ColorPro","","Blog","Final","Insert (R)","ViewSonic","ViewSonic®","LEGAL-TM"),
("SYW_Projector_Copy Review_V2_Feedback","B2C","Projector","Projector","","Social","V2","Remove 'just', it makes the claim sound smaller","just by closing the curtains","by closing the curtains","STYLE-FILLER"),
]
for i,(src,vert,b2c,fam,sku,ch,rnd,ex,orig,sug,cat) in enumerate(rows,1):
    ws.append([i,src,"",vert,b2c,fam,sku,ch,rnd,F,ex,orig,sug,cat,"","","",N])
wb.save("docs/QA_Feedback_Audit_FIXTURE.xlsx"); print("fixture rows",len(rows))
