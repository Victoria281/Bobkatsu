"""Add import metadata without resetting business data. Run from the project root with -m."""
from dotenv import load_dotenv
load_dotenv()
from backend.store import Repository
from backend.importer import SpreadsheetReader, TelegramImporter


def migrate(repository):
    repository.initialize()
    importer=TelegramImporter(repository,SpreadsheetReader(repository))
    count=0
    for buyer in repository.snapshot()['Buyers']:
        if repository.operational('buyer_sync',buyer['id']) is None:
            repository.operational('buyer_sync',buyer['id'],importer.state(buyer['id']))
            count+=1
    return count


if __name__=='__main__':
    print('Initialized manual import metadata for',migrate(Repository()),'buyers. No import or sync was started.')
