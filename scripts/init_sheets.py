from dotenv import load_dotenv
load_dotenv()
from backend.store import Repository

if __name__ == '__main__':
    repository = Repository(demo=False)
    repository.initialize()
    print('Business database tabs initialized. No source billing spreadsheets were modified.')
