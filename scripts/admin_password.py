from getpass import getpass
from argon2 import PasswordHasher

if __name__ == '__main__':
    print(PasswordHasher().hash(getpass('New admin password: ')))
