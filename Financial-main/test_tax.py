import urllib.request
import json

url = 'http://localhost:8003/query'
headers = {'Content-Type': 'application/json'}
payload = {'query': 'كم تبلغ قيمة الضرائب التي سددها البنك عن أرباح عام 2024؟'}

data = json.dumps(payload).encode('utf-8')
req = urllib.request.Request(url, method='POST', headers=headers, data=data)

try:
    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.loads(response.read().decode('utf-8'))
        print('ANSWER:')
        print(result.get('answer', 'No answer found'))
        print('\nSOURCES:')
        for s in result.get('sources', []):
            print('- ' + str(s.get('source_type')) + ': ' + str(s.get('text'))[:150].replace('\n', ' '))
except Exception as e:
    print('API test failed: ' + str(e))
