from utils.db_with_connetcion import Db
import pandas as pd


class Generete(Db):
    def __init__(self):
        super().__init__()

    def run(self, country):
        data = self.get_data_db(country)
        df = pd.DataFrame(data)
        df = df.drop(columns=['id', 'status'])
        df.to_excel(f"booking_{country}.xlsx", index=False)


    def get_data_db(self, country):
        sql = f"SELECT * FROM booking_com where status = 1 and country='{country}'"
        rows = self.select(sql, with_column_names=True)
        return rows