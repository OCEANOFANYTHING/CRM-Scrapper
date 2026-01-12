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

async def scrape_multiple_leads(url, num_leads=5, delay_seconds=5, gpu_enabled=True):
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
            
            print(f"\nLead {lead_num} completed in {lead_total_time:.2f}s (Scrape: {scraping_time:.2f}s, Parse: {parsing_time:.2f}s)")
            
            # Navigate to next record if not the last lead
            if lead_num < num_leads:
                print(f"\nWaiting {delay_seconds} seconds before next lead...")
                await asyncio.sleep(delay_seconds)
                
                # Click next record button
                success = await click_next_record(page)
                if not success:
                    print(f"\nWarning: Could not navigate to next lead. Stopping at lead {lead_num}.")
                    break
    
    finally:
        # Clean up
        if browser:
            await browser.close()
        if p:
            await p.stop()
    
    return all_leads_data

async def main():
    # Load configuration
    config = configparser.ConfigParser()
    config.read('config.cfg')
    
    url = config['SCRAPER']['url']
    num_leads = int(config['SCRAPER']['num_leads'])
    delay_seconds = int(config['SCRAPER']['delay_seconds'])
    output_json_file = config['SCRAPER']['output_json_file']
    gpu_enabled = config['SCRAPER'].getboolean('gpu_enabled')
    
    print("Starting OCR-based web scraping...")
    print("=" * 60)
    
    # Configuration
    print(f"Configuration: Scraping {num_leads} leads with {delay_seconds}s delay between each")
    print("=" * 60)
    
    # Start overall timer
    overall_start_time = time.time()
    
    # Scrape multiple leads
    all_leads_data = await scrape_multiple_leads(url, num_leads=num_leads, delay_seconds=delay_seconds, gpu_enabled=gpu_enabled)
    
    # Save all leads to JSON file
    saving_start_time = time.time()
    with open(output_json_file, "w", encoding="utf-8") as f:
        json.dump(all_leads_data, f, indent=2, ensure_ascii=False)
    saving_duration = time.time() - saving_start_time
    
    # Calculate and display timing information
    overall_end_time = time.time()
    total_duration = overall_end_time - overall_start_time
    
    print("\n" + "=" * 60)
    print("SCRAPING SUMMARY")
    print("=" * 60)
    print(f"Total Leads Scraped: {len(all_leads_data)}")
    print(f"Data saved to: {output_json_file}")
    
    print("\n" + "=" * 60)
    print("PERFORMANCE METRICS")
    print("=" * 60)
    print(f"Total Time:           {total_duration:.2f} seconds")
    print(f"Saving Time:          {saving_duration:.4f} seconds")
    print(f"Average per Lead:     {total_duration/len(all_leads_data):.2f} seconds")
    print(f"Delay Time (total):   {delay_seconds * (len(all_leads_data) - 1)} seconds")
    print(f"Active Scraping Time: {total_duration - (delay_seconds * (len(all_leads_data) - 1)):.2f} seconds")
    print("=" * 60)
    
    print("\n" + "=" * 60)
    print("SCRAPED LEADS SUMMARY:")
    print("=" * 60)
    for i, lead in enumerate(all_leads_data, 1):
        account_name = lead.get("account_information", {}).get("account_name", "N/A")
        contact_name = lead.get("contact_information", {}).get("full_name", "N/A")
        print(f"Lead {i}: {account_name} - {contact_name}")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())
