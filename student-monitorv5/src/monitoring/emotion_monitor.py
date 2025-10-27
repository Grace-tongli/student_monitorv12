"""
编程情绪监控系统 - 安全版本
使用更安全的方法避免 Tkinter 资源清理问题
"""

import csv
import time
import threading
import os
from datetime import datetime
import tkinter as tk
from tkinter import ttk
import logging
import queue
import sys
import weakref

# 动态计算项目根目录
current_file = os.path.abspath(__file__)
src_dir = os.path.dirname(current_file)
monitoring_dir = os.path.dirname(src_dir)
project_root = os.path.dirname(monitoring_dir)

# 配置日志
log_dir = os.path.join(project_root, 'logs')
os.makedirs(log_dir, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(log_dir, 'emotion_monitor.log')),
        logging.StreamHandler()
    ]
)


class SafeEmotionMonitor:
    """
    安全的情绪监控器，避免 Tkinter 资源清理问题
    """

    def __init__(self, student_name, interval=120, output_file=None, stop_event=None):
        self.student_name = student_name
        self.interval = interval

        # 动态设置输出文件路径
        if output_file is None:
            data_dir = os.path.join(project_root, 'data')
            output_file = os.path.join(data_dir, 'emotion_performance.csv')

        self.output_file = self._add_student_prefix(output_file)
        self.is_running = False
        self.thread = None
        self.stop_event = stop_event or threading.Event()
        self.gui_queue = queue.Queue()
        self.gui_thread = None
        self.response_received = threading.Event()
        self._gui_ready = threading.Event()

        # 使用弱引用避免循环引用
        self._gui_manager_ref = None

        # 确保输出目录存在
        os.makedirs(os.path.dirname(self.output_file), exist_ok=True)

        # 确保输出文件存在
        self.init_output_file()

        logging.info(f"安全情绪监控器初始化完成，学生: {student_name}, 间隔: {interval}秒")

    def _add_student_prefix(self, file_path):
        """为文件路径添加学生前缀"""
        dir_name = os.path.dirname(file_path)
        base_name = os.path.basename(file_path)
        return os.path.join(dir_name, f"{self.student_name}_{base_name}")

    def init_output_file(self):
        """初始化输出文件"""
        if not os.path.exists(self.output_file):
            try:
                with open(self.output_file, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['timestamp', 'emotion', 'description'])
                logging.info(f"创建新的输出文件: {self.output_file}")
            except Exception as e:
                logging.error(f"创建输出文件失败: {str(e)}")

    def save_response(self, emotion, description):
        """保存情绪响应到CSV文件"""
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        try:
            with open(self.output_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow([timestamp, emotion, description])
            logging.info(f"记录情绪: {emotion} - {description}")
        except Exception as e:
            logging.error(f"保存情绪响应失败: {str(e)}")

    def start(self):
        """启动情绪监控器"""
        if not self.is_running:
            logging.info("启动安全情绪监控器")
            self.is_running = True

            # 创建 GUI 管理器
            gui_manager = SafeGUIManager(self)
            self._gui_manager_ref = weakref.ref(gui_manager)

            # 启动 GUI 线程
            self.gui_thread = threading.Thread(target=gui_manager.run_gui)
            self.gui_thread.daemon = True
            self.gui_thread.start()
            logging.info("GUI线程已启动")

            # 等待 GUI 初始化完成
            if not self._gui_ready.wait(timeout=10):
                logging.error("GUI初始化超时，情绪监控器启动失败")
                self.is_running = False
                return False
            else:
                logging.info("GUI初始化完成，情绪监控器启动成功")

            # 启动提示线程
            self.thread = threading.Thread(target=self.periodic_prompt)
            self.thread.daemon = True
            self.thread.start()
            logging.info("提示线程已启动")

            return True
        return False

    def stop(self):
        """停止情绪监控器 - 极简停止方法"""
        if self.is_running:
            logging.info("停止安全情绪监控器")
            self.is_running = False

            # 设置停止事件
            self.stop_event.set()

            # 发送退出命令到 GUI 队列
            try:
                self.gui_queue.put(('quit', None))
                logging.info("已发送退出命令到GUI线程")
            except:
                logging.warning("发送退出命令到GUI线程失败")

            # 不等待线程，直接返回
            logging.info("情绪监控器停止命令已发送，立即返回")

            # 清除引用，帮助垃圾回收
            self._gui_manager_ref = None

    def show_emotion_scale(self):
        """显示情绪量表窗口（线程安全）"""
        if not self.is_running or self.stop_event.is_set():
            return False

        # 发送显示命令到GUI队列
        try:
            self.gui_queue.put(('show_dialog', None))
            logging.info("已发送显示情绪量表命令")
            return True
        except Exception as e:
            logging.error(f"发送显示命令失败: {str(e)}")
            return False

    def periodic_prompt(self):
        """定期弹出情绪量表"""
        logging.info(f"开始定期提示，间隔: {self.interval}秒")

        prompt_count = 0
        while self.is_running and not self.stop_event.is_set():
            try:
                # 等待间隔时间
                for i in range(self.interval):
                    if not self.is_running or self.stop_event.is_set():
                        logging.info("情绪监控器已停止，退出定期提示")
                        return
                    time.sleep(1)

                if self.is_running and not self.stop_event.is_set():
                    prompt_count += 1
                    logging.info(f"第{prompt_count}次弹出情绪量表...")
                    self.show_emotion_scale()

            except Exception as e:
                logging.error(f"定期提示错误: {str(e)}")
                time.sleep(1)

        logging.info("定期提示循环结束")

    def run(self):
        """运行情绪监控器"""
        if self.start():
            try:
                # 保持主线程运行
                while self.is_running and not self.stop_event.is_set():
                    time.sleep(1)
            except KeyboardInterrupt:
                logging.info("收到键盘中断信号")
                self.stop()
            except Exception as e:
                logging.error(f"运行情绪监控器时发生错误: {str(e)}")
                self.stop()
        else:
            logging.error("情绪监控器启动失败")


class SafeGUIManager:
    """
    安全的 GUI 管理器，完全隔离 Tkinter 资源
    """

    def __init__(self, monitor):
        self.monitor = monitor
        self.root = None
        self._current_window = None
        self._gui_ready = monitor._gui_ready

    def run_gui(self):
        """运行 GUI"""
        try:
            logging.info("安全GUI管理器开始运行")

            # 创建主窗口但不显示
            self.root = tk.Tk()
            self.root.title("情绪监控器")
            self.root.withdraw()

            # 设置窗口在屏幕外
            self.root.geometry("1x1+10000+10000")

            # GUI已准备好
            self._gui_ready.set()
            logging.info("安全GUI初始化完成")

            # 启动GUI事件处理循环
            self.process_gui_events()

            # 运行Tkinter主循环
            logging.info("启动安全Tkinter主循环")
            self.root.mainloop()
            logging.info("安全Tkinter主循环结束")

        except Exception as e:
            logging.error(f"安全GUI管理器错误: {str(e)}")
        finally:
            # 极简清理，避免触发任何 Tkinter 清理问题
            self.minimal_cleanup()
            logging.info("安全GUI管理器退出")

    def minimal_cleanup(self):
        """极简清理，避免触发 Tkinter 问题"""
        try:
            # 不主动销毁任何东西，让 Python 垃圾回收处理
            if self._current_window:
                self._current_window = None

            if self.root:
                # 只退出主循环，不销毁窗口
                try:
                    self.root.quit()
                except:
                    pass
                self.root = None
        except:
            pass

    def process_gui_events(self):
        """处理GUI事件"""
        try:
            # 处理队列中的命令
            try:
                command, args = self.monitor.gui_queue.get_nowait()
                if command == 'show_dialog':
                    self._show_emotion_scale()
                elif command == 'close_dialog':
                    self._close_dialog()
                elif command == 'quit':
                    self._close_dialog()
                    if self.root:
                        self.root.quit()
                    return
            except queue.Empty:
                pass

            # 检查停止事件
            if self.monitor.stop_event.is_set():
                if self.root:
                    self.root.quit()
                return

            # 继续处理事件
            if self.root:
                self.root.after(100, self.process_gui_events)

        except Exception as e:
            logging.error(f"处理GUI事件错误: {str(e)}")
            if self.root:
                self.root.after(100, self.process_gui_events)

    def _show_emotion_scale(self):
        """显示情绪量表窗口"""
        if not self.root or self.monitor.stop_event.is_set():
            return

        try:
            # 如果窗口已经存在，先关闭
            if self._current_window:
                self._close_dialog()

            # 创建新窗口
            self._current_window = tk.Toplevel(self.root)
            self._current_window.title("编程情绪微量表")
            self._current_window.geometry("600x400")

            # 增强窗口置顶和可见性
            self._current_window.attributes("-topmost", True)
            self._current_window.focus_force()
            self._current_window.grab_set()

            # 设置窗口位置为屏幕中央
            self._current_window.update_idletasks()
            width = 600
            height = 400
            screen_width = self._current_window.winfo_screenwidth()
            screen_height = self._current_window.winfo_screenheight()
            x = (screen_width - width) // 2
            y = (screen_height - height) // 2
            self._current_window.geometry(f"{width}x{height}+{x}+{y}")

            self._current_window.resizable(False, False)
            self._current_window.protocol("WM_DELETE_WINDOW", lambda: self.on_dialog_close())

            # 创建主框架
            main_frame = ttk.Frame(self._current_window, padding=20)
            main_frame.pack(fill=tk.BOTH, expand=True)

            # 标题
            title_label = ttk.Label(
                main_frame,
                text="编程情绪微量表",
                font=("Arial", 18, "bold")
            )
            title_label.pack(pady=(0, 15))

            question_label = ttk.Label(
                main_frame,
                text="问题：当前最符合你状态的描述是？",
                font=("Arial", 14)
            )
            question_label.pack(pady=(0, 25))

            # 情绪选项
            emotions = [
                {"letter": "A", "name": "专注", "description": "流畅编码，完全投入"},
                {"letter": "B", "name": "无聊", "description": "简单重复，缺乏挑战"},
                {"letter": "C", "name": "沮丧", "description": "反复报错，难以解决"},
                {"letter": "D", "name": "困惑", "description": "思路卡壳，不知方向"}
            ]

            # 创建选项按钮 - 不使用 StringVar
            for emotion in emotions:
                frame = ttk.Frame(main_frame, padding=10)
                frame.pack(fill=tk.X, pady=8, padx=15)

                option_text = f"{emotion['letter']}. {emotion['name']}（{emotion['description']}）"

                # 使用 lambda 直接传递情绪值，避免使用 StringVar
                rb = ttk.Radiobutton(
                    frame,
                    text=option_text,
                    command=lambda e=emotion: self.on_emotion_selected(e)
                )
                rb.pack(anchor=tk.W)

            # 关闭按钮
            close_btn = ttk.Button(
                main_frame,
                text="关闭窗口（不保存）",
                command=lambda: self.on_dialog_close()
            )
            close_btn.pack(pady=25)

            # 显示窗口
            self._current_window.deiconify()
            logging.info("情绪量表窗口创建完成并显示")

        except Exception as e:
            logging.error(f"显示情绪量表错误: {str(e)}")

    def _close_dialog(self):
        """关闭对话框"""
        if self._current_window:
            try:
                self._current_window.destroy()
                self._current_window = None
            except:
                self._current_window = None

    def on_emotion_selected(self, emotion):
        """处理情绪选择"""
        try:
            # 保存响应
            option_text = f"{emotion['letter']}.{emotion['name']}（{emotion['description']}）"
            self.monitor.save_response(emotion['name'], option_text)

            # 关闭对话框
            self._close_dialog()
            self.monitor.response_received.set()

            logging.info(f"情绪选择已保存: {emotion['name']}")
        except Exception as e:
            logging.error(f"处理情绪选择错误: {str(e)}")
            self.monitor.response_received.set()

    def on_dialog_close(self):
        """处理对话框关闭"""
        self._close_dialog()
        self.monitor.response_received.set()


# 保持向后兼容性
EmotionMonitor = SafeEmotionMonitor