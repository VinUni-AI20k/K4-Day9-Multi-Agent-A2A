import json, glob

my_files = sorted(glob.glob('output/EC_*.json'))
diff_count = 0
diff_details = []

for my_path in my_files:
    fname = my_path.replace('\\', '/').split('/')[-1]
    ref_path = f'D:/Vinunilab1/DAY09_2A202601118_NguyenMaiHoangAnh/output/{fname}'
    try:
        my_d = json.loads(open(my_path, encoding='utf-8').read())
        ref_d = json.loads(open(ref_path, encoding='utf-8').read())
    except Exception as e:
        print(f'Error reading {fname}: {e}')
        continue

    diffs = []
    
    # 1. Primary issue
    if my_d['case_assessment']['primary_issue'] != ref_d['case_assessment']['primary_issue']:
        diffs.append(f"primary_issue: MY={my_d['case_assessment']['primary_issue']} vs REF={ref_d['case_assessment']['primary_issue']}")

    # 2. Secondary issues
    if my_d['case_assessment']['secondary_issues'] != ref_d['case_assessment']['secondary_issues']:
        diffs.append(f"secondary_issues: MY={my_d['case_assessment']['secondary_issues']} vs REF={ref_d['case_assessment']['secondary_issues']}")

    # 3. Category names
    if my_d['product_context']['category_names'] != ref_d['product_context']['category_names']:
        diffs.append(f"category_names: MY={my_d['product_context']['category_names']} vs REF={ref_d['product_context']['category_names']}")

    # 4. Evidence IDs
    if my_d['evidence_ids'] != ref_d['evidence_ids']:
        diffs.append(f"evidence_ids: MY={my_d['evidence_ids']} vs REF={ref_d['evidence_ids']}")

    # 5. Financial refund
    if my_d['financial_resolution']['recommended_refund_brl'] != ref_d['financial_resolution']['recommended_refund_brl']:
        diffs.append(f"refund: MY={my_d['financial_resolution']['recommended_refund_brl']} vs REF={ref_d['financial_resolution']['recommended_refund_brl']}")

    if diffs:
        diff_count += 1
        diff_details.append(f"{fname}: {' | '.join(diffs)}")

print(f"Total files with diffs: {diff_count}/50\n")
for d in diff_details[:20]:
    print("  ", d)
