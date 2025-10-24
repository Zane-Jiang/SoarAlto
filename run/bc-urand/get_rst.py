import os
import re

base_dir = "rst"
th_list = ["out-th0.log", "out-th1.log", "out-th2.log","out-th9.log"]

result = {}

for subdir in os.listdir(base_dir):
    sub_path = os.path.join(base_dir, subdir)
    if os.path.isdir(sub_path):
        times = []
        for th_file in th_list:
            file_path = os.path.join(sub_path, th_file)
            avg_time = ""
            if os.path.exists(file_path):
                with open(file_path) as f:
                    for line in f:
                        m = re.match(r"Average Time:\s*([\d\.]+)", line)
                        if m:
                            avg_time = m.group(1)
                            break
            times.append(avg_time)
        result[subdir] = times


modes = list(result.keys())
data = list(result.values())

header = [""] + modes
print("\t".join(header))
table_data = []
for i in range(4):
    row = [f"{i}"] + [data[j][i] for j in range(len(modes))]
    print("\t".join(row))
    table_data.append(row)

import matplotlib.pyplot as plt
fig, ax = plt.subplots()
ax.axis('off')
table = ax.table(cellText=table_data, colLabels=header, loc='center')
table.auto_set_font_size(True)
table.scale(1.2, 1.2)
plt.savefig(os.path.join(base_dir, "result_time_all.png"), bbox_inches='tight')
plt.close()