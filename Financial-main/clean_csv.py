import csv
import re

def clean_csv(file_path):
    # Regex to match (Page X) or Page X case-insensitive
    # Patterns: (Page 4), Page 4, (Page 13), etc.
    # We catch patterns like (Page 4), Page 4, (Page 0)
    page_pattern = re.compile(r'\(?Page \d+\)?', re.IGNORECASE)
    
    rows = []
    with open(file_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        for row in reader:
            # Clean both question and answer, though usually it's in the answer
            row['question'] = page_pattern.sub('', row['question']).strip()
            row['answer'] = page_pattern.sub('', row['answer']).strip()
            # Clean up extra spaces that might be left after deletion
            row['answer'] = re.sub(r'\s+', ' ', row['answer'])
            rows.append(row)
            
    with open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

if __name__ == "__main__":
    clean_csv('نسبة_نمو_الارباح.csv')
    print("Successfully cleaned page numbers from نسبة_نمو_الارباح.csv")
