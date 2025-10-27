"""
键盘行为实时监控与分析系统（含按键记录功能）
注意：本功能仅可在获得明确授权的考试场景使用，需严格遵守隐私保护法规
功能：
1. 持续监控键盘输入并记录按键内容
2. 每2分钟自动分析一次键盘使用情况
3. 将分析结果和按键序列分别保存到文件
4. 按ESC键停止整个系统
"""

import csv
import time
import os
import numpy as np
import pandas as pd
import threading
from datetime import datetime, timedelta
from pynput import keyboard
from pynput.keyboard import Key, Listener
import logging
import hashlib  # 用于简单加密文件名（增强隐私保护）
import traceback


class KeyboardMonitor:
    def __init__(self, student_name, analysis_interval=120,
                 output_file="../../data/keyboard_performance.csv",
                 key_sequence_dir="../../data/key_sequences", stop_event=None):
        """
        初始化键盘监控器
        :param student_name: 学生用户名（用于文件前缀）
        :param analysis_interval: 分析间隔（秒）
        :param output_file: 分析结果输出文件路径
        :param key_sequence_dir: 按键序列存储目录
        :param stop_event: 停止事件
        """
        self.student_name = student_name  # 保存学生用户名
        self.analysis_interval = analysis_interval
        # 生成带学生前缀的输出文件路径
        self.output_file = self._add_student_prefix(output_file)
        self.key_sequence_dir = key_sequence_dir
        self.events = []  # 存储键盘事件
        self.key_sequence = []  # 存储详细按键序列（含按下/释放）
        self.analysis_results = []  # 存储分析结果
        self.is_listening = False
        self.listener = None
        self.analysis_thread = None
        self.start_time = None
        self.last_analysis_time = None
        self.lock = threading.Lock()
        self.stop_event = stop_event or threading.Event()
        self.last_key_press_time = None

        # 定义特殊键集合（用于计算特殊键比例）
        self.special_keys = {
            # 功能键
            'f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8', 'f9', 'f10', 'f11', 'f12',
            # 控制键
            'ctrl', 'alt', 'shift', 'cmd', 'win', 'menu',
            # 导航键
            'up', 'down', 'left', 'right', 'home', 'end', 'page_up', 'page_down',
            # 编辑键
            'insert', 'delete', 'backspace', 'enter', 'tab', 'caps_lock', 'num_lock', 'scroll_lock',
            # 其他特殊键
            'print_screen', 'pause', 'esc'
        }

        # 确保输出目录存在
        os.makedirs(os.path.dirname(self.output_file), exist_ok=True)
        os.makedirs(self.key_sequence_dir, exist_ok=True)

        # 初始化分析结果文件
        self.init_analysis_file()

        # 测试目录访问权限
        self.test_directory_access()

        logging.info(f"键盘监控器初始化完成，输出文件: {self.output_file}")
        logging.info(f"按键序列存储目录: {self.key_sequence_dir}")

    def test_directory_access(self):
        """测试目录访问权限"""
        test_file = os.path.join(self.key_sequence_dir, "test_write.txt")
        try:
            with open(test_file, 'w') as f:
                f.write("test")
            os.remove(test_file)
            logging.info(f"目录 {self.key_sequence_dir} 写入测试成功")
        except Exception as e:
            logging.error(f"目录 {self.key_sequence_dir} 写入测试失败: {str(e)}")

    def _add_student_prefix(self, file_path):
        """为文件路径添加学生前缀"""
        dir_name = os.path.dirname(file_path)
        base_name = os.path.basename(file_path)
        return os.path.join(dir_name, f"{self.student_name}_{base_name}")

    def init_analysis_file(self):
        """初始化分析结果文件"""
        if not os.path.exists(self.output_file):
            with open(self.output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'start_time', 'end_time', 'duration_sec', 'total_keypresses',
                    'median_ikd', 'p95_ikd', 'mad', 'auto_correction_rate',
                    'space_rate', 'backspace_count', 'space_count',
                    'caps_lock_count', 'special_key_count', 'special_key_rate',  # 新增：大写锁定次数、特殊键次数和特殊键比例
                    'key_sequence_file'  # 关联的按键序列文件名
                ])
            logging.info(f"创建新的输出文件: {self.output_file}")

    def on_press(self, key):
        """处理按键按下事件"""
        try:
            # 处理特殊按键
            if hasattr(key, 'char') and key.char is not None:
                key_name = key.char
            else:
                key_name = str(key)
                # 简化特殊按键名称
                if key_name.startswith('Key.'):
                    key_name = key_name[4:]  # 移除 'Key.' 前缀

            event = {
                'timestamp': datetime.now(),
                'event_type': 'key_down',
                'key': key_name,
                'duration': 0.0
            }

            with self.lock:
                self.events.append(event)
                # 记录到按键序列
                self.key_sequence.append({
                    'timestamp': event['timestamp'],
                    'event_type': 'press',
                    'key': key_name
                })
                logging.debug(f"按键按下: {key_name}")

            return True
        except Exception as e:
            logging.error(f"处理按键按下事件时出错: {str(e)}")
            return True

    def on_release(self, key):
        """处理按键释放事件"""
        try:
            # 处理特殊按键
            if hasattr(key, 'char') and key.char is not None:
                key_name = key.char
            else:
                key_name = str(key)
                if key_name.startswith('Key.'):
                    key_name = key_name[4:]  # 移除 'Key.' 前缀

            # 查找对应的按下事件
            press_event = None
            with self.lock:
                for event in reversed(self.events):
                    if event['event_type'] == 'key_down' and event['key'] == key_name:
                        press_event = event
                        break

            if press_event:
                duration = (datetime.now() - press_event['timestamp']).total_seconds()
                event = {
                    'timestamp': datetime.now(),
                    'event_type': 'key_release',
                    'key': key_name,
                    'duration': round(duration, 3)
                }

                with self.lock:
                    self.events.append(event)
                    # 记录到按键序列
                    self.key_sequence.append({
                        'timestamp': event['timestamp'],
                        'event_type': 'release',
                        'key': key_name,
                        'duration': round(duration, 3)
                    })
                logging.debug(f"按键释放: {key_name}, 时长: {duration:.3f}s")

            # 停止监听的热键（ESC键）
            if key == Key.esc:
                logging.info("检测到ESC键，停止整个系统...")
                self.stop_event.set()  # 设置停止事件
                self.stop_listener()
                return False

            return True
        except Exception as e:
            logging.error(f"处理按键释放事件时出错: {str(e)}")
            return True

    def start_listener(self):
        """启动键盘监听器"""
        if not self.is_listening:
            logging.info("键盘监听已启动... 按ESC键停止")
            self.is_listening = True
            self.start_time = datetime.now()
            self.last_analysis_time = self.start_time

            # 启动监听线程
            try:
                self.listener = Listener(
                    on_press=self.on_press,
                    on_release=self.on_release
                )
                self.listener.start()
                logging.info("键盘监听器线程已启动")
            except Exception as e:
                logging.error(f"启动键盘监听器失败: {str(e)}")
                self.is_listening = False
                return

            # 启动分析线程
            self.analysis_thread = threading.Thread(target=self.periodic_analysis)
            self.analysis_thread.daemon = True
            self.analysis_thread.start()
            logging.info("分析线程已启动")

    def stop_listener(self):
        """停止键盘监听器"""
        if self.is_listening:
            logging.info("停止键盘监听...")
            self.is_listening = False

            if self.listener and self.listener.is_alive():
                try:
                    self.listener.stop()
                    logging.info("键盘监听器已停止")
                except Exception as e:
                    logging.error(f"停止键盘监听器时出错: {str(e)}")

            # 执行最后一次分析（包含按键序列保存）
            try:
                self.analyze_period()
            except Exception as e:
                logging.error(f"最后一次分析失败: {str(e)}")

    def periodic_analysis(self):
        """定期执行分析"""
        logging.info(f"分析线程启动，间隔: {self.analysis_interval}秒")

        while self.is_listening and not self.stop_event.is_set():
            try:
                current_time = datetime.now()
                elapsed = (current_time - self.last_analysis_time).total_seconds()

                if elapsed >= self.analysis_interval:
                    logging.info(f"执行定期分析，已过去 {elapsed:.1f} 秒")
                    self.analyze_period()
                    self.last_analysis_time = current_time

                time.sleep(1)
            except Exception as e:
                logging.error(f"分析线程出错: {str(e)}")
                time.sleep(1)

    def calculate_typing_metrics(self, key_events):
        """
        计算打字相关指标
        :param key_events: 按键事件列表
        :return: (median_ikd, p95_ikd, mad)
        """
        if len(key_events) < 2:
            return 0.0, 0.0, 0.0

        # 提取按键按下事件并按时间排序
        key_down_events = [e for e in key_events if e['event_type'] == 'key_down']
        key_down_events.sort(key=lambda x: x['timestamp'])

        # 计算按键间隔（Inter-Key Delay）
        ikd_values = []
        for i in range(1, len(key_down_events)):
            time_diff = (key_down_events[i]['timestamp'] - key_down_events[i - 1]['timestamp']).total_seconds()
            # 过滤掉异常大的间隔（可能表示暂停），这里设置5秒为阈值
            if time_diff < 5.0:
                ikd_values.append(time_diff)

        if not ikd_values:
            return 0.0, 0.0, 0.0

        # 转换为numpy数组便于计算
        ikd_array = np.array(ikd_values)

        # 计算中位数
        median_ikd = np.median(ikd_array)

        # 计算95百分位数
        p95_ikd = np.percentile(ikd_array, 95)

        # 计算平均绝对偏差（MAD）
        mad = np.mean(np.abs(ikd_array - np.mean(ikd_array)))

        return round(median_ikd, 3), round(p95_ikd, 3), round(mad, 3)

    def save_key_sequence(self, start_time, end_time):
        """保存按键序列到加密命名的文件（增强隐私保护）"""
        if not self.key_sequence:
            logging.warning(f"按键序列为空，不保存文件。当前按键序列长度: {len(self.key_sequence)}")
            return None

        # 生成基于时间和学生名的加密文件名
        time_str = start_time.strftime('%Y%m%d_%H%M%S')
        # 加入学生名进行哈希，确保文件名唯一且包含学生标识
        hash_str = f"{self.student_name}_{time_str}"
        file_hash = hashlib.md5(hash_str.encode()).hexdigest()[:16]
        key_file = f"key_seq_{self.student_name}_{file_hash}.csv"
        key_file_path = os.path.join(self.key_sequence_dir, key_file)

        # 调试信息
        logging.info(f"准备保存按键序列，路径: {key_file_path}")
        logging.info(f"按键序列包含 {len(self.key_sequence)} 个事件")

        try:
            # 确保目录存在
            os.makedirs(self.key_sequence_dir, exist_ok=True)
            logging.info(f"目录确认存在: {self.key_sequence_dir}")

            with open(key_file_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['timestamp', 'event_type', 'key', 'duration'])

                event_count = 0
                for item in self.key_sequence:
                    writer.writerow([
                        item['timestamp'].strftime('%Y-%m-%d %H:%M:%S.%f'),
                        item['event_type'],
                        item['key'],
                        item.get('duration', '')  # 释放事件才有duration
                    ])
                    event_count += 1

                logging.info(f"成功写入 {event_count} 个按键事件到文件")

            # 验证文件是否真的创建了
            if os.path.exists(key_file_path):
                file_size = os.path.getsize(key_file_path)
                logging.info(f"文件创建成功: {key_file_path}, 大小: {file_size} 字节")
            else:
                logging.error(f"文件创建失败: {key_file_path} 不存在")
                return None

            return key_file  # 返回文件名用于关联分析结果
        except Exception as e:
            logging.error(f"保存按键序列失败: {str(e)}")
            logging.error(traceback.format_exc())
            return None

    def analyze_period(self):
        """分析当前时间段的数据"""
        with self.lock:
            # 复制并清空当前事件列表
            current_events = self.events.copy()
            self.events = []

            # 复制并清空当前按键序列
            current_key_sequence = self.key_sequence.copy()
            self.key_sequence = []

        # 调试信息
        logging.info(f"分析周期开始 - 事件数: {len(current_events)}, 按键序列数: {len(current_key_sequence)}")

        if not current_events:
            logging.info("当前时间段内无键盘事件，跳过分析")
            return

        # 计算时间范围
        start_time = current_events[0]['timestamp']
        end_time = current_events[-1]['timestamp']
        duration = (end_time - start_time).total_seconds()

        # 保存按键序列 - 使用当前按键序列的副本
        # 注意：这里需要临时将当前按键序列设置回实例变量，因为save_key_sequence方法使用self.key_sequence
        original_key_sequence = self.key_sequence
        self.key_sequence = current_key_sequence  # 临时设置
        key_sequence_file = self.save_key_sequence(start_time, end_time)
        self.key_sequence = original_key_sequence  # 恢复

        # 统计基本按键信息
        key_down_events = [e for e in current_events if e['event_type'] == 'key_down']
        total_keypresses = len(key_down_events)
        backspace_count = len([e for e in key_down_events if e['key'] == 'backspace'])
        space_count = len([e for e in key_down_events if e['key'] == 'space'])

        # 新增：统计大写锁定次数和特殊键次数
        caps_lock_count = len([e for e in key_down_events if e['key'] == 'caps_lock'])
        special_key_count = len([e for e in key_down_events if e['key'] in self.special_keys])
        special_key_rate = round(special_key_count / total_keypresses if total_keypresses > 0 else 0, 3)

        # 计算打字指标
        median_ikd, p95_ikd, mad = self.calculate_typing_metrics(current_events)

        analysis_result = {
            'start_time': start_time.strftime('%Y-%m-%d %H:%M:%S'),
            'end_time': end_time.strftime('%Y-%m-%d %H:%M:%S'),
            'duration_sec': round(duration, 2),
            'total_keypresses': total_keypresses,
            'median_ikd': median_ikd,
            'p95_ikd': p95_ikd,
            'mad': mad,
            'auto_correction_rate': round(backspace_count / total_keypresses if total_keypresses > 0 else 0, 3),
            'space_rate': round(space_count / total_keypresses if total_keypresses > 0 else 0, 3),
            'backspace_count': backspace_count,
            'space_count': space_count,
            'caps_lock_count': caps_lock_count,  # 新增：大写锁定次数
            'special_key_count': special_key_count,  # 新增：特殊键次数
            'special_key_rate': special_key_rate,  # 新增：特殊键比例
            'key_sequence_file': key_sequence_file
        }

        # 保存分析结果
        self.analysis_results.append(analysis_result)
        with open(self.output_file, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                analysis_result['start_time'],
                analysis_result['end_time'],
                analysis_result['duration_sec'],
                analysis_result['total_keypresses'],
                analysis_result['median_ikd'],
                analysis_result['p95_ikd'],
                analysis_result['mad'],
                analysis_result['auto_correction_rate'],
                analysis_result['space_rate'],
                analysis_result['backspace_count'],
                analysis_result['space_count'],
                analysis_result['caps_lock_count'],  # 新增：大写锁定次数
                analysis_result['special_key_count'],  # 新增：特殊键次数
                analysis_result['special_key_rate'],  # 新增：特殊键比例
                analysis_result['key_sequence_file']
            ])

        logging.info(f"分析完成: {start_time} 至 {end_time}, 按键次数: {total_keypresses}")
        logging.info(f"打字指标 - 中位间隔: {median_ikd}s, 95百分位: {p95_ikd}s, 平均偏差: {mad}s")
        logging.info(
            f"大写锁定次数: {caps_lock_count}, 特殊键次数: {special_key_count}, 特殊键比例: {special_key_rate}")
        logging.info(f"按键序列文件: {key_sequence_file}")

    def run(self):
        """运行监控器主循环"""
        self.start_listener()
        while self.is_listening and not self.stop_event.is_set():
            time.sleep(1)
        self.stop_listener()


# 使用示例
if __name__ == "__main__":
    # 配置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler("keyboard_monitor.log", encoding='utf-8'),
            logging.StreamHandler()
        ]
    )

    # 创建监控器实例
    monitor = KeyboardMonitor(
        student_name="test_student",
        analysis_interval=120  # 2分钟分析一次
    )

    try:
        # 运行监控
        monitor.run()
    except KeyboardInterrupt:
        logging.info("程序被用户中断")
    except Exception as e:
        logging.error(f"程序运行出错: {str(e)}")
    finally:
        monitor.stop_listener()