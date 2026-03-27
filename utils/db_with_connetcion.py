from mysql.connector import connect, Error
from dotenv import load_dotenv
from utils.logger import Logger
import os
import time


load_dotenv(override=True)


class Db():
    def __init__(self):
        self._logger = Logger().get_logger(__name__)
        self.connecting()

    def __del__(self):
        self.close_connection()

    def connecting(self, max_retries=10, delay=5) -> None:    
        for i in range(max_retries):
            try:
                self.connection = connect(
                    host=os.getenv('DB_HOST',''),
                    port=int(os.getenv('DB_PORT', 3306)),
                    user=os.getenv('DB_USER',''),
                    password=os.getenv('DB_PASS',''),
                    database=os.getenv('DB_NAME','')
                )
                self.cursor = self.connection.cursor()
                return 
            except Error as e:
                time.sleep(delay)
        raise Exception("Could not connect to the database after multiple attempts")

    def insert(self, sql, params):
        self.cursor.execute(sql, params)
        self.connection.commit()

    def select(self, sql: str, with_column_names=False) -> list:
        self.cursor.execute(sql)
        rows = self.cursor.fetchall() 
        if with_column_names:
            column_names = [desc[0] for desc in self.cursor.description]
            return [dict(zip(column_names, row)) for row in rows]
        return rows
        
    def close_connection(self):
        self.connection.close()

    def getMaxId(self, id_name: str, baseName: str):
        sql = f"SELECT MAX({id_name}) FROM {baseName}"
        maxid = self.select(sql)
        if maxid[0][0]!=None:
            return int(maxid[0][0])+1
        else:
            return 1


