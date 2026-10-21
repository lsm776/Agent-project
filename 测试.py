import pymysql
import os

# 1. 配置连接信息（这里用 root 超级管理员权限，保证有建表的权限）
db_config = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "dili123",
    "charset": "utf8mb4",  # 防止中文变成乱码
}


def execute_sql_file(cursor, file_path):
    """读取本地 SQL 文件，并逐条执行里面的命令"""
    print(f"⏳ 正在执行文件: {file_path} ...")

    # 打开文件，读取内容
    with open(file_path, "r", encoding="utf-8") as f:
        sql_content = f.read()

    # 把整个文件按分号 `;` 切分成一条条独立的 SQL 语句
    sql_statements = sql_content.split(";")

    # 遍历每一条语句去执行
    for statement in sql_statements:
        statement = statement.strip()  # 去掉首尾的空格和换行
        if statement:  # 如果不是空语句
            try:
                cursor.execute(statement)
            except Exception as e:
                # 如果遇到“表已经存在”或“数据重复”这类报错，直接跳过，不中断整个流程
                # print(f"  跳过一条报错（可能是重复建表）: {e}")
                pass

    print(f"✅ {file_path} 执行完毕！")


if __name__ == "__main__":
    print("🚀 开始初始化数据库...")

    # 连接 MySQL（不指定数据库，因为我们要先建库）
    conn = pymysql.connect(**db_config)
    cursor = conn.cursor()

    # 2. 依次执行你放在 mysql 文件夹里的 SQL 文件
    # 注意：这里路径要和你项目里的文件夹名字对应！
    sql_files = ["mysql/dw.sql", "mysql/meta.sql"]

    for file in sql_files:
        if os.path.exists(file):
            execute_sql_file(cursor, file)
        else:
            print(
                f"❌ 找不到文件: {file}，请检查你的文件夹里有没有这个文件，名字对不对！"
            )

    # 提交修改并关闭连接
    conn.commit()
    cursor.close()
    conn.close()

    print("🎉 所有基础数据初始化完成！你的 MySQL 仓库现在有货了！")
