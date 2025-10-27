"""
Flask Web应用：提供监控系统的Web界面
"""

from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import threading
import time
import os
import csv
import json
from datetime import datetime
import sys
import logging
from logging.handlers import RotatingFileHandler
from functools import wraps  # 用于装饰器
from monitoring.emotion_monitor import SafeEmotionMonitor as EmotionMonitor


# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 导入监控器类
from monitoring.keyboard_monitor import KeyboardMonitor
from monitoring.mouse_monitor import MouseMonitor
from monitoring.emotion_monitor import EmotionMonitor  # 新增导入

# 获取项目根目录的绝对路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR = os.path.join(BASE_DIR, 'static')

app = Flask(__name__,
            template_folder=TEMPLATE_DIR,
            static_folder=STATIC_DIR)
app.secret_key = 'your_secret_key_here_change_in_production'  # 请在生产环境中更改

# 配置日志
log_dir = os.path.join(BASE_DIR, 'logs')
os.makedirs(log_dir, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        RotatingFileHandler(
            os.path.join(log_dir, 'app.log'),
            maxBytes=1024 * 1024,  # 1MB
            backupCount=5
        ),
        logging.StreamHandler()
    ]
)

# 监控器实例 - 使用字典存储每个用户的监控器
user_monitors = {}  # 格式: {username: {'keyboard': monitor_instance, 'mouse': monitor_instance, ...}}
stop_events = {}  # 格式: {username: stop_event_instance}

# 用户数据文件路径
USERS_FILE = os.path.join(BASE_DIR, 'data', 'users.json')


# 加载用户数据函数
def load_users():
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logging.error(f"加载用户数据失败: {str(e)}")
            return {}
    return {}


# 保存用户数据函数
def save_users(users_data):
    try:
        # 确保数据目录存在
        os.makedirs(os.path.dirname(USERS_FILE), exist_ok=True)

        with open(USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(users_data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logging.error(f"保存用户数据失败: {str(e)}")
        return False


# 初始化用户数据库
users = load_users()
# 如果没有用户，添加默认用户
if not users:
    users = {
        'admin': {'password': 'admin123', 'role': 'admin', 'consented': True},  # 管理员默认已同意
        'student1': {'password': 'student123', 'role': 'student', 'consented': False},
        'student2': {'password': 'student123', 'role': 'student', 'consented': False}
    }
    save_users(users)


# 访问控制装饰器 - 检查是否已登录
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)

    return decorated_function


# 访问控制装饰器 - 检查是否已同意知情同意书
def require_consent(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' in session and session['role'] == 'student':
            users_data = load_users()
            if not users_data.get(session['username'], {}).get('consented', False):
                return redirect(url_for('consent'))
        return f(*args, **kwargs)

    return decorated_function


# 访问控制装饰器 - 检查是否为管理员
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'username' not in session or session['role'] != 'admin':
            return redirect(url_for('login'))
        return f(*args, **kwargs)

    return decorated_function


@app.route('/')
def index():
    if 'username' in session:
        if session['role'] == 'admin':
            return redirect(url_for('admin_dashboard'))
        else:
            # 学生登录后先检查是否已同意
            users_data = load_users()
            if users_data.get(session['username'], {}).get('consented', False):
                return redirect(url_for('student_dashboard'))
            else:
                return redirect(url_for('consent'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    success = request.args.get('success')
    error = request.args.get('error')  # 接收不同意的错误提示
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        # 重新加载用户数据，确保获取最新
        users = load_users()

        if username in users and users[username]['password'] == password:
            session['username'] = username
            session['role'] = users[username]['role']
            logging.info(f"用户 {username} 登录成功")
            return redirect(url_for('index'))
        else:
            logging.warning(f"登录失败: 用户名 {username}")
            return render_template('login.html', error='用户名或密码错误')

    return render_template('login.html', success=success, error=error)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        role = request.form.get('role', 'student')  # 默认角色为学生

        # 验证输入
        if not username or not password:
            return render_template('register.html', error='用户名和密码不能为空')

        if password != confirm_password:
            return render_template('register.html', error='密码确认不匹配')

        # 重新加载用户数据，确保获取最新
        users = load_users()

        if username in users:
            return render_template('register.html', error='用户名已存在')

        # 添加consented字段，默认为False
        users[username] = {
            'password': password,
            'role': role,
            'consented': False  # 新用户默认未同意
        }
        if save_users(users):
            logging.info(f"新用户注册成功: {username}, 角色: {role}")
            return redirect(url_for('login', success='注册成功，请登录'))
        else:
            return render_template('register.html', error='注册失败，请稍后重试')

    return render_template('register.html')


# 知情同意处理路由
@app.route('/consent', methods=['GET', 'POST'])
def consent():
    if 'username' not in session:
        return redirect(url_for('login'))

    # 如果是管理员，直接跳过
    if session['role'] == 'admin':
        return redirect(url_for('admin_dashboard'))

    # 如果已经同意过，直接进入仪表板
    users_data = load_users()
    if users_data.get(session['username'], {}).get('consented', False):
        return redirect(url_for('student_dashboard'))

    if request.method == 'POST':
        consent_choice = request.form.get('consent')
        if consent_choice == 'agree':
            # 记录学生已同意
            users_data = load_users()
            if session['username'] in users_data:
                users_data[session['username']]['consented'] = True
                save_users(users_data)
            return redirect(url_for('student_dashboard'))
        else:
            # 不同意则退出登录
            session.pop('username', None)
            session.pop('role', None)
            return redirect(url_for('login', error='您必须同意知情同意书才能使用系统'))

    return render_template('consent_form.html')


@app.route('/logout')
def logout():
    username = session.get('username', '未知用户')

    # 登出时停止监控
    if username in user_monitors:
        stop_monitoring(username)

    session.pop('username', None)
    session.pop('role', None)
    logging.info(f"用户 {username} 退出登录")
    return redirect(url_for('login'))


@app.route('/admin')
@admin_required
def admin_dashboard():
    # 获取所有注册的学生用户
    users_data = load_users()
    students = []

    for username, user_info in users_data.items():
        if user_info.get('role') == 'student':
            # 检查学生是否有监控数据文件
            data_dir = os.path.join(BASE_DIR, 'data')
            mouse_file = os.path.join(data_dir, f"{username}_mouse_performance.csv")
            keyboard_file = os.path.join(data_dir, f"{username}_keyboard_performance.csv")

            # 获取最后活动时间
            last_active = "暂无活动"
            if os.path.exists(mouse_file):
                try:
                    with open(mouse_file, 'r', newline='', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        rows = list(reader)
                        if rows:
                            last_active = rows[-1].get('end_time', '暂无活动')
                except:
                    pass
            elif os.path.exists(keyboard_file):
                try:
                    with open(keyboard_file, 'r', newline='', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        rows = list(reader)
                        if rows:
                            last_active = rows[-1].get('end_time', '暂无活动')
                except:
                    pass

            # 检查监控状态
            monitoring = False
            if username in user_monitors:
                monitoring = (user_monitors[username].get('keyboard') and user_monitors[username][
                    'keyboard'].is_listening) or \
                             (user_monitors[username].get('mouse') and user_monitors[username]['mouse'].is_listening)

            students.append({
                'name': username,
                'monitoring': monitoring,
                'last_active': last_active,
                'data_files': {
                    'mouse': os.path.exists(mouse_file),
                    'keyboard': os.path.exists(keyboard_file),
                    'emotion': os.path.exists(os.path.join(data_dir, f"{username}_emotion_performance.csv"))
                }
            })

    return render_template('admin_dashboard.html', name=session['username'], students=students)


@app.route('/student')
@login_required
@require_consent
def student_dashboard():
    if session['role'] != 'student':
        return redirect(url_for('index'))

    username = session['username']

    # 检查监控状态
    status = {
        'mouse': False,
        'keyboard': False,
        'start_time': None
    }

    if username in user_monitors:
        if user_monitors[username].get('mouse'):
            status['mouse'] = user_monitors[username]['mouse'].is_listening

        if user_monitors[username].get('keyboard'):
            status['keyboard'] = user_monitors[username]['keyboard'].is_listening

        if status['mouse'] or status['keyboard']:
            # 获取开始时间
            if user_monitors[username].get('mouse') and user_monitors[username]['mouse'].start_time:
                status['start_time'] = user_monitors[username]['mouse'].start_time.strftime('%Y-%m-%d %H:%M:%S')
            elif user_monitors[username].get('keyboard') and user_monitors[username]['keyboard'].start_time:
                status['start_time'] = user_monitors[username]['keyboard'].start_time.strftime('%Y-%m-%d %H:%M:%S')

    return render_template('student_dashboard.html', name=username, status=status)


# API: 启动监控
@app.route('/api/start_monitoring', methods=['POST'])
@login_required
@require_consent
def start_monitoring_api():
    if session['role'] != 'student':
        return jsonify({'success': False, 'message': '权限不足'})

    username = session['username']
    data = request.get_json()
    monitor_type = data.get('type', 'all')

    # 如果已有监控器在运行，先停止
    if username in user_monitors:
        stop_monitoring(username)

    # 创建停止事件
    stop_event = threading.Event()
    stop_events[username] = stop_event

    # 初始化监控器字典
    user_monitors[username] = {}

    data_dir = os.path.join(BASE_DIR, 'data')
    key_sequences_dir = os.path.join(data_dir, 'key_sequences')

    # 确保目录存在
    os.makedirs(key_sequences_dir, exist_ok=True)
    logging.info(f"按键序列目录: {key_sequences_dir}")

    # 启动情绪监控（新增）
    try:
        emotion_monitor = EmotionMonitor(
            student_name=username,
            interval=120,  # 每2分钟弹出一次
            output_file=os.path.join(data_dir, 'emotion_performance.csv'),
            stop_event=stop_event
        )
        user_monitors[username]['emotion'] = emotion_monitor
        emotion_monitor.start()
        logging.info(f"用户 {username} 的情绪监控已启动")
    except Exception as e:
        logging.error(f"启动情绪监控失败: {str(e)}")

    # 启动键盘监控
    if monitor_type in ['all', 'keyboard']:
        try:
            kb_monitor = KeyboardMonitor(
                student_name=username,
                analysis_interval=120,
                output_file=os.path.join(data_dir, 'keyboard_performance.csv'),
                key_sequence_dir=key_sequences_dir,
                stop_event=stop_event
            )
            user_monitors[username]['keyboard'] = kb_monitor
            kb_monitor.start_listener()
            logging.info(f"用户 {username} 的键盘监控已启动，按键序列将保存到: {key_sequences_dir}")
        except Exception as e:
            logging.error(f"启动键盘监控失败: {str(e)}")
            return jsonify({'success': False, 'message': f'启动键盘监控失败: {str(e)}'})

    # 启动鼠标监控
    if monitor_type in ['all', 'mouse']:
        try:
            mouse_monitor = MouseMonitor(
                analysis_interval=120,
                output_file=os.path.join(data_dir, f'{username}_mouse_performance.csv'),
                stop_event=stop_event
            )
            user_monitors[username]['mouse'] = mouse_monitor
            mouse_monitor.start_listener()
            logging.info(f"用户 {username} 的鼠标监控已启动")
        except Exception as e:
            logging.error(f"启动鼠标监控失败: {str(e)}")
            # 如果键盘监控已启动，需要停止它
            if 'keyboard' in user_monitors[username]:
                user_monitors[username]['keyboard'].stop_listener()
                del user_monitors[username]['keyboard']
            return jsonify({'success': False, 'message': f'启动鼠标监控失败: {str(e)}'})

    return jsonify({'success': True, 'message': '监控已启动'})


# API: 停止监控
@app.route('/api/stop_monitoring', methods=['POST'])
@login_required
def stop_monitoring_api():
    username = session['username']

    # 使用线程来执行停止操作，避免阻塞请求
    def async_stop():
        try:
            stop_monitoring(username)
        except Exception as e:
            logging.error(f"异步停止监控失败: {str(e)}")

    stop_thread = threading.Thread(target=async_stop)
    stop_thread.daemon = True
    stop_thread.start()

    # 立即返回响应，不等待监控器完全停止
    return jsonify({'success': True, 'message': '停止监控命令已发送'})


# 修改停止监控逻辑，使用极简停止方法
def stop_monitoring(username):
    if username not in user_monitors:
        return {'success': False, 'message': '没有运行中的监控器'}

    try:
        # 设置停止事件
        if username in stop_events:
            stop_events[username].set()

        # 停止所有监控器
        monitors_to_stop = user_monitors.get(username, {}).copy()

        for monitor_type, monitor in monitors_to_stop.items():
            try:
                logging.info(f"正在停止用户 {username} 的{monitor_type}监控...")

                if hasattr(monitor, 'stop'):
                    # 所有监控器使用统一的停止方法
                    monitor.stop()
                elif hasattr(monitor, 'stop_listener'):
                    monitor.stop_listener()

                logging.info(f"用户 {username} 的{monitor_type}监控停止命令已发送")

            except Exception as e:
                logging.error(f"停止{monitor_type}监控时出错: {str(e)}")

        # 立即返回，不等待清理完成
        # 移除监控器记录
        if username in user_monitors:
            del user_monitors[username]

        # 最后删除停止事件
        if username in stop_events:
            del stop_events[username]

        logging.info(f"用户 {username} 的监控停止流程完成")
        return {'success': True, 'message': '监控已停止'}

    except Exception as e:
        logging.error(f"停止监控失败: {str(e)}")
        # 即使出错也尝试清理资源
        if username in user_monitors:
            del user_monitors[username]
        if username in stop_events:
            del stop_events[username]
        return {'success': False, 'message': f'停止监控失败: {str(e)}'}

# API: 获取监控数据
@app.route('/api/monitoring_data')
@login_required
@require_consent
def get_monitoring_data():
    if session['role'] != 'student':
        return jsonify({'error': '权限不足'})

    username = session['username']
    data_type = request.args.get('type', 'mouse')
    data_dir = os.path.join(BASE_DIR, 'data')

    # 确定要读取的文件
    if data_type == 'mouse':
        file_path = os.path.join(data_dir, f'{username}_mouse_performance.csv')
    elif data_type == 'keyboard':
        file_path = os.path.join(data_dir, f'{username}_keyboard_performance.csv')
    else:
        return jsonify({'error': '不支持的数据类型'})

    # 读取数据
    try:
        if not os.path.exists(file_path):
            return jsonify({'data': []})

        data = []
        with open(file_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            # 只返回最近的20条记录
            for row in list(reader)[-20:]:
                if data_type == 'mouse':
                    data.append({
                        'time': row['end_time'],
                        'action': f"移动熵: {row['move_entropy']}",
                        'position': f"点击: {row['click_count']}, 滚动: {row['scroll_count']}"
                    })
                elif data_type == 'keyboard':
                    data.append({
                        'time': row['end_time'],
                        'key': f"总按键: {row['total_keypresses']}",
                        'duration': f"退格率: {row['auto_correction_rate']}"
                    })

        return jsonify({'data': data})
    except Exception as e:
        logging.error(f"读取监控数据失败: {str(e)}")
        return jsonify({'error': f'读取数据失败: {str(e)}'})


# API: 管理员获取学生监控数据
@app.route('/api/student_monitoring_data')
@admin_required
def get_student_monitoring_data():
    student = request.args.get('student')
    data_type = request.args.get('type', 'mouse')
    data_dir = os.path.join(BASE_DIR, 'data')

    if not student:
        return jsonify({'error': '未指定学生'})

    # 确定要读取的文件
    if data_type == 'mouse':
        file_path = os.path.join(data_dir, f'{student}_mouse_performance.csv')
    elif data_type == 'keyboard':
        file_path = os.path.join(data_dir, f'{student}_keyboard_performance.csv')
    elif data_type == 'emotion':
        file_path = os.path.join(data_dir, f'{student}_emotion_performance.csv')
    else:
        return jsonify({'error': '不支持的数据类型'})

    # 读取数据
    try:
        if not os.path.exists(file_path):
            return jsonify({'data': []})

        data = []
        with open(file_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            # 只返回最近的20条记录
            for row in list(reader)[-20:]:
                if data_type == 'mouse':
                    data.append({
                        'time': row['end_time'],
                        'action': f"移动熵: {row['move_entropy']}",
                        'position': f"({row['avg_speed']} px/s)",
                        'duration': row['duration_sec'],
                        'clicks': row['click_count']
                    })
                elif data_type == 'keyboard':
                    data.append({
                        'time': row['end_time'],
                        'key': f"总按键: {row['total_keypresses']}",
                        'duration': row['duration_sec'],
                        'backspace_rate': row['auto_correction_rate']
                    })
                elif data_type == 'emotion':
                    data.append({
                        'time': row.get('timestamp', ''),
                        'emotion': row.get('emotion_type', ''),
                        'description': row.get('description', '')
                    })

        return jsonify({'data': data})
    except Exception as e:
        logging.error(f"读取学生 {student} 的{data_type}数据失败: {str(e)}")
        return jsonify({'error': f'读取数据失败: {str(e)}'})


# API: 保存情绪选择
@app.route('/api/save_emotion_selected', methods=['POST'])
@login_required
@require_consent
def save_emotion_selected():
    if session['role'] != 'student':
        return jsonify({'success': False, 'message': '权限不足'})

    username = session['username']
    data = request.get_json()
    mood_type = data.get('mood_type')

    if not mood_type:
        return jsonify({'success': False, 'message': '未指定情绪类型'})

    # 情绪类型映射
    mood_map = {
        'A': '专注',
        'B': '无聊',
        'C': '困惑',
        'D': '沮丧'
    }

    try:
        data_dir = os.path.join(BASE_DIR, 'data')
        os.makedirs(data_dir, exist_ok=True)
        file_path = os.path.join(data_dir, f'{username}_emotion_performance.csv')

        # 检查文件是否存在，如果不存在则创建并写入表头
        file_exists = os.path.exists(file_path)

        with open(file_path, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(['timestamp', 'emotion_type', 'description'])

            # 写入情绪数据
            writer.writerow([
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                mood_type,
                mood_map.get(mood_type, '未知')
            ])

        logging.info(f"用户 {username} 保存了情绪数据: {mood_type}")
        return jsonify({'success': True})
    except Exception as e:
        logging.error(f"保存情绪数据失败: {str(e)}")
        return jsonify({'success': False, 'message': f'保存失败: {str(e)}'})


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)