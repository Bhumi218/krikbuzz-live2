from database import client, db

print("Database Name:", db.name)
print("Collections:", db.list_collection_names())

client.close()