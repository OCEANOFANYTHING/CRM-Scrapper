import asyncio
from playwright.async_api import async_playwright
from PIL import Image
import easyocr
import io
import numpy as np
import json
import re
import time
import configparser
import tkinter as tk
from tkinter import ttk, scrolledtext
import threading
import queue

async def scrape_with_ocr(url, page=None, browser=None, reader=None, is_first_load=True, gpu_enabled=True):
    """
    Scrape a webpage using OCR technology to extract all text content.
    
    Args:
        url (str): The URL of the webpage to scrape
        page: Existing page object (for navigation between leads)
        browser: Existing browser object
        reader: Existing OCR reader (to avoid reinitialization)
        is_first_load (bool): Whether this is the first page load
    
    Returns:
        tuple: (extracted_text, page, browser, reader)
    """
    should_close = False
    
    if page is None:
        p = await async_playwright().__aenter__()
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        should_close = True
        
        # Navigate to the URL only on first load
        print(f"Navigating to {url}...")
        await page.goto(url, wait_until="load")
    
    # Wait for page to fully load
    await page.wait_for_timeout(2000)
    
    # Take a full page screenshot
    print("Taking screenshot...")
    screenshot_bytes = await page.screenshot(full_page=True)
    
    # Convert screenshot to PIL Image
    print("Processing screenshot with OCR...")
    image = Image.open(io.BytesIO(screenshot_bytes))
    
    # Convert PIL Image to numpy array for EasyOCR
    image_np = np.array(image)
    
    # Initialize EasyOCR reader only once
    if reader is None:
        print("Initializing OCR reader (this may take a moment on first run)...")
        reader = easyocr.Reader(['en'], gpu=gpu_enabled)
    
    # Extract text using OCR
    print("Extracting text from image...")
    results = reader.readtext(image_np)
    
    # Combine all detected text
    extracted_text = '\n'.join([text[1] for text in results])
    
    if should_close:
        await browser.close()
        return extracted_text, None, None, reader
    
    return extracted_text, page, browser, reader

def parse_crm_data(text_content):
    """
    Parse the OCR extracted text and organize it into a structured dictionary.
    
    Args:
        text_content (str): Raw text extracted from OCR
    
    Returns:
        dict: Organized data with appropriate key-value pairs
    """
    lines = [line.strip() for line in text_content.split('\n') if line.strip()]
    
    crm_data = {
        "account_information": {},
        "contact_information": {},
        "business_details": {},
        "opportunity_details": {},
        "financial_information": {},
        "location_information": {},
        "ui_actions": []
    }
    
    # Helper function to get next non-header line
    def get_next_value(start_idx, skip_patterns=None):
        if skip_patterns is None:
            skip_patterns = []
        for j in range(start_idx + 1, min(start_idx + 5, len(lines))):
            line_lower = lines[j].lower()
            # Skip known header patterns
            if any(pattern in line_lower for pattern in skip_patterns):
                continue
            return lines[j]
        return None
    
    # Parse line by line
    i = 0
    while i < len(lines):
        line = lines[i]
        line_lower = line.lower()
        
        # Account Name (comes before contact name)
        if line_lower == "account name":
            # Next line after "Contact Full Name" is the account name
            if i + 2 < len(lines) and "contact full name" in lines[i + 1].lower():
                if i + 3 < len(lines):
                    crm_data["account_information"]["account_name"] = lines[i + 3]
                    i += 3
                    continue
        
        # Contact Full Name
        elif line_lower == "contact full name":
            value = get_next_value(i)
            if value:
                crm_data["contact_information"]["full_name"] = value
        
        # Account Record Type
        elif line_lower == "account record type":
            # Skip "Industry" header
            value = get_next_value(i, ["industry", "account record type"])
            if value and value.lower() != "business":
                crm_data["account_information"]["record_type"] = value
            elif i + 2 < len(lines) and lines[i + 1].lower() == "industry":
                if i + 3 < len(lines) and lines[i + 2].lower() == "business":
                    crm_data["account_information"]["record_type"] = lines[i + 2]
        
        # Industry
        elif line_lower == "industry":
            # Skip "Business" and get the actual industry
            for j in range(i + 1, min(i + 4, len(lines))):
                if lines[j].lower() not in ["business", "years in business", "industry"]:
                    crm_data["business_details"]["industry"] = lines[j]
                    break
        
        # Years in Business
        elif line_lower == "years in business":
            # Look for a number or "Business Phone"
            for j in range(i + 1, min(i + 4, len(lines))):
                if lines[j].isdigit():
                    crm_data["business_details"]["years_in_business"] = int(lines[j])
                    break
                elif "business phone" in lines[j].lower():
                    # Number should be before this
                    if j > 0 and lines[j - 1].isdigit():
                        crm_data["business_details"]["years_in_business"] = int(lines[j - 1])
                    break
        
        # Business Phone
        elif line_lower == "business phone":
            value = get_next_value(i)
            if value and ('(' in value or ')' in value or '-' in value):
                crm_data["contact_information"]["business_phone"] = value
        
        # Primary Contact Mobile Phone
        elif "primary contact mobile" in line_lower:
            # Skip "Contact Phone" header
            for j in range(i + 1, min(i + 4, len(lines))):
                if "contact phone" not in lines[j].lower() and ('(' in lines[j] or ')' in lines[j]):
                    crm_data["contact_information"]["mobile_phone"] = lines[j]
                    break
        
        # Contact Phone (second phone number)
        elif line_lower == "contact phone":
            value = get_next_value(i)
            if value and ('(' in value or ')' in value or '-' in value):
                crm_data["contact_information"]["contact_phone"] = value
        
        # Date of Most Recent Closed-Lost Opp
        elif "date of most recent closed-lost opp" in line_lower:
            # Skip "Last CL Rep" header and get date
            for j in range(i + 1, min(i + 4, len(lines))):
                if re.match(r'\d{2}/\d{2}/\d{4}', lines[j]):
                    crm_data["opportunity_details"]["most_recent_closed_lost_date"] = lines[j]
                    break
        
        # Last CL Rep
        elif line_lower == "last cl rep":
            # Skip date and get rep name
            for j in range(i + 1, min(i + 4, len(lines))):
                if not re.match(r'\d{2}/\d{2}/\d{4}', lines[j]) and "last loss reason" not in lines[j].lower():
                    crm_data["opportunity_details"]["last_rep"] = lines[j]
                    break
        
        # Last Loss Reason
        elif line_lower == "last loss reason":
            # Skip "Most Recent Monthly Gross Sales" header
            for j in range(i + 1, min(i + 4, len(lines))):
                if "most recent" not in lines[j].lower() and "$" not in lines[j] and "S" not in lines[j]:
                    crm_data["opportunity_details"]["loss_reason"] = lines[j]
                    break
        
        # Most Recent Monthly Gross Sales
        elif "most recent monthly gross sales" in line_lower:
            # Look for dollar amount
            for j in range(i + 1, min(i + 4, len(lines))):
                if ('$' in lines[j] or 'S' in lines[j]) and any(c.isdigit() for c in lines[j]):
                    crm_data["financial_information"]["monthly_gross_sales"] = lines[j].replace('S', '$')
                    break
        
        # Most Recent Annual Gross Sales
        elif "most recent annual" in line_lower:
            # Skip "Gross Sales" and "Advisor Notes" headers
            for j in range(i + 1, min(i + 6, len(lines))):
                if "gross sales" in lines[j].lower() or "advisor notes" in lines[j].lower():
                    continue
                if ('$' in lines[j] or 'S' in lines[j]) and any(c.isdigit() for c in lines[j]):
                    crm_data["financial_information"]["annual_gross_sales"] = lines[j].replace('S', '$')
                    break
        
        # Advisor Notes
        elif line_lower == "advisor notes":
            value = get_next_value(i, ["advisor notes"])
            if value and '$' not in value and 'S' not in value:
                crm_data["business_details"]["advisor_notes"] = value
        
        # Physical State Province
        elif "physical state province" in line_lower or (line_lower == "physical" and i + 1 < len(lines) and "state province" in lines[i + 1].lower()):
            # Skip "Local" and "Time" headers
            for j in range(i + 1, min(i + 5, len(lines))):
                if lines[j].lower() not in ["local", "state province", "time (short)", "time"]:
                    if "am" not in lines[j].lower() and "pm" not in lines[j].lower():
                        crm_data["location_information"]["state"] = lines[j]
                        break
        
        # Local Time (Short)
        elif "local" in line_lower and i + 1 < len(lines) and "time" in lines[i + 1].lower():
            # Look for time with AM/PM
            for j in range(i + 2, min(i + 5, len(lines))):
                if "am" in lines[j].lower() or "pm" in lines[j].lower():
                    crm_data["location_information"]["local_time"] = lines[j]
                    break
        
        # Timezone (Full)
        elif "timezone" in line_lower and "full" in line_lower:
            # Skip "Report Record Count" and get timezone name
            for j in range(i + 1, min(i + 4, len(lines))):
                if "report" not in lines[j].lower() and "time" in lines[j].lower():
                    crm_data["location_information"]["timezone"] = lines[j]
                    break
        
        i += 1
    
    # Extract UI Actions
    ui_actions = ["send text", "send email", "send form", "create opportunity", 
                  "report dnc", "report duplicate", "back to list", "back t0 list", "next record"]
    
    for action in ui_actions:
        if action in text_content.lower():
            action_name = action.replace("back t0 list", "back to list").title()
            if action_name not in crm_data["ui_actions"]:
                crm_data["ui_actions"].append(action_name)
    
    # Clean up empty dictionaries and lists
    crm_data = {k: v for k, v in crm_data.items() if v}
    
    return crm_data

async def click_next_record(page):
    """
    Click the 'Next Record' button to navigate to the next lead.
    
    Args:
        page: Playwright page object
    
    Returns:
        bool: True if navigation was successful, False otherwise
    """
    try:
        # Try to find and click the "Next Record" button
        # Common selectors for next record button
        selectors = [
            'text="Next Record"',
            'text="next record"',
            'button:has-text("Next Record")',
            'button:has-text("next record")',
            '[aria-label="Next Record"]',
            '.next-record',
            '#next-record'
        ]
        
        for selector in selectors:
            try:
                element = await page.query_selector(selector)
                if element:
                    print("Clicking 'Next Record' button...")
                    await element.click()
                    await page.wait_for_timeout(1000)  # Wait for navigation
                    return True
            except:
                continue
        
        print("Warning: Could not find 'Next Record' button")
        return False
    except Exception as e:
        print(f"Error navigating to next record: {e}")
        return False

async def scrape_multiple_leads(url, num_leads=5, delay_seconds=5, gpu_enabled=True, progress_queue=None):
    """
    Scrape multiple leads with a delay between each scrape.
    
    Args:
        url (str): The URL of the CRM webpage
        num_leads (int): Number of leads to scrape
        delay_seconds (int): Delay between each lead scraping
    
    Returns:
        list: List of structured data for all scraped leads
    """
    all_leads_data = []
    page = None
    browser = None
    reader = None
    p = None
    
    try:
        # Initialize Playwright and browser
        p = await async_playwright().__aenter__()
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        
        # Navigate to initial URL
        print(f"Navigating to {url}...")
        await page.goto(url, wait_until="load")
        await page.wait_for_timeout(2000)
        
        for lead_num in range(1, num_leads + 1):
            if progress_queue:
                progress_queue.put(f"Starting lead {lead_num} of {num_leads}")
            print(f"\n{'='*60}")
            print(f"SCRAPING LEAD {lead_num} of {num_leads}")
            print(f"{'='*60}")
            
            lead_start_time = time.time()
            
            # Scrape current lead
            scraping_start = time.time()
            text_content, page, browser, reader = await scrape_with_ocr(
                url, page=page, browser=browser, reader=reader, is_first_load=(lead_num == 1), gpu_enabled=gpu_enabled
            )
            scraping_time = time.time() - scraping_start
            
            # Parse the data
            parsing_start = time.time()
            structured_data = parse_crm_data(text_content)
            structured_data["lead_number"] = lead_num
            structured_data["scrape_timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
            parsing_time = time.time() - parsing_start
            
            all_leads_data.append(structured_data)
            
            lead_total_time = time.time() - lead_start_time
            
            if progress_queue:
                progress_queue.put(f"Completed lead {lead_num} in {lead_total_time:.2f}s")
            print(f"\nLead {lead_num} completed in {lead_total_time:.2f}s (Scrape: {scraping_time:.2f}s, Parse: {parsing_time:.2f}s)")
            
            # Navigate to next record if not the last lead
            if lead_num < num_leads:
                if progress_queue:
                    progress_queue.put(f"Waiting {delay_seconds} seconds before next lead...")
                print(f"\nWaiting {delay_seconds} seconds before next lead...")
                await asyncio.sleep(delay_seconds)
                
                # Click next record button
                success = await click_next_record(page)
                if not success:
                    if progress_queue:
                        progress_queue.put(f"Warning: Could not navigate to next lead. Stopping at lead {lead_num}.")
                    print(f"\nWarning: Could not navigate to next lead. Stopping at lead {lead_num}.")
                    break
    
    finally:
        # Clean up
        if browser:
            await browser.close()
        if p:
            await p.stop()
    
    if progress_queue:
        progress_queue.put(("DATA", all_leads_data))
    
    return all_leads_data

class ScrapingGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("CRM Scrapper")
        self.root.geometry("1000x700")
        
        # Progress queue
        self.progress_queue = queue.Queue()
        
        # Create widgets
        self.create_widgets()
        
        # Load config
        self.load_config()
        
        # Poll the queue
        self.root.after(100, self.check_queue)
    
    def create_widgets(self):
        # Frame for controls
        control_frame = ttk.Frame(self.root)
        control_frame.pack(pady=10, padx=10, fill=tk.X)
        
        # Start button
        self.start_btn = ttk.Button(control_frame, text="Start Scraping", command=self.start_scraping)
        self.start_btn.pack(side=tk.LEFT, padx=5)
        
        # Progress bar
        self.progress = ttk.Progressbar(control_frame, orient="horizontal", length=400, mode="determinate")
        self.progress.pack(side=tk.LEFT, padx=5)
        
        # Log text
        log_frame = ttk.LabelFrame(self.root, text="Progress Log")
        log_frame.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        # Data table
        data_frame = ttk.LabelFrame(self.root, text="Scraped Data")
        data_frame.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)
        
        # Treeview for table
        columns = ("Lead #", "Account Name", "Contact Name", "Business Phone", "Mobile Phone", "Industry", "State")
        self.tree = ttk.Treeview(data_frame, columns=columns, show="headings", height=10)
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=120)
        
        scrollbar = ttk.Scrollbar(data_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
    def load_config(self):
        self.config = configparser.ConfigParser()
        self.config.read('config.cfg')
        self.num_leads = int(self.config['SCRAPER']['num_leads'])
        self.url = self.config['SCRAPER']['url']
        self.delay_seconds = int(self.config['SCRAPER']['delay_seconds'])
        self.output_json_file = self.config['SCRAPER']['output_json_file']
        self.gpu_enabled = self.config['SCRAPER'].getboolean('gpu_enabled')
    
    def start_scraping(self):
        self.start_btn.config(state=tk.DISABLED)
        self.progress["maximum"] = self.num_leads
        self.progress["value"] = 0
        self.log_text.delete(1.0, tk.END)
        # Clear tree
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # Start scraping in thread
        threading.Thread(target=self.run_scraping, daemon=True).start()
    
    def run_scraping(self):
        try:
            all_leads_data = asyncio.run(scrape_multiple_leads(
                self.url, num_leads=self.num_leads, delay_seconds=self.delay_seconds, 
                gpu_enabled=self.gpu_enabled, progress_queue=self.progress_queue
            ))
            # Save to file
            with open(self.output_json_file, "w", encoding="utf-8") as f:
                json.dump(all_leads_data, f, indent=2, ensure_ascii=False)
            self.progress_queue.put("Scraping completed and data saved!")
        except Exception as e:
            self.progress_queue.put(f"Error: {str(e)}")
    
    def check_queue(self):
        try:
            while True:
                msg = self.progress_queue.get_nowait()
                if isinstance(msg, tuple) and msg[0] == "DATA":
                    self.populate_table(msg[1])
                else:
                    self.log_text.insert(tk.END, msg + "\n")
                    self.log_text.see(tk.END)
                    if "Completed lead" in msg:
                        self.progress["value"] += 1
        except queue.Empty:
            pass
        self.root.after(100, self.check_queue)
    
    def populate_table(self, data):
        for lead in data:
            account_name = lead.get("account_information", {}).get("account_name", "N/A")
            contact_name = lead.get("contact_information", {}).get("full_name", "N/A")
            business_phone = lead.get("contact_information", {}).get("business_phone", "N/A")
            mobile_phone = lead.get("contact_information", {}).get("mobile_phone", "N/A")
            industry = lead.get("business_details", {}).get("industry", "N/A")
            state = lead.get("location_information", {}).get("state", "N/A")
            lead_num = lead.get("lead_number", "N/A")
            
            self.tree.insert("", tk.END, values=(lead_num, account_name, contact_name, business_phone, mobile_phone, industry, state))

async def main():
    # For console mode, uncomment below
    # url = "https://oceanofanything.github.io/SalesCRM/"
    # print("Starting OCR-based web scraping...")
    # ... (rest of console code)
    pass

if __name__ == "__main__":
    root = tk.Tk()
    app = ScrapingGUI(root)
    root.mainloop()
