/* SPDX-License-Identifier: GPL-2.0 */
/* k73: 44 条 lens 槽位名 -> 实际定义符号的真函数转发（不用 asm .set，.set 对未定义符号不产生重定位） */
#include <linux/i2c.h>
#include <linux/fs.h>
#include <linux/spinlock.h>

extern int AK7371AF_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int AK7371AF_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return AK7371AF_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long AK7371AF_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long AK7371AF_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return AK7371AF_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int AK7371AF_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int AK7371AF_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return AK7371AF_Release_Main(a_pstInode, a_pstFile);
}

extern int AK7371AF_GetFileName_Main(unsigned char *pFileName);
int AK7371AF_GetFileName_Main2(unsigned char *pFileName)
{
	return AK7371AF_GetFileName_Main(pFileName);
}

extern int DW9718TAF_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int DW9718TAF_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return DW9718TAF_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long DW9718TAF_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long DW9718TAF_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return DW9718TAF_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int DW9718TAF_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int DW9718TAF_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return DW9718TAF_Release_Main(a_pstInode, a_pstFile);
}

extern int DW9718TAF_GetFileName_Main(unsigned char *pFileName);
int DW9718TAF_GetFileName_Main2(unsigned char *pFileName)
{
	return DW9718TAF_GetFileName_Main(pFileName);
}

extern int LC898217AF_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int LC898217AF_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return LC898217AF_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long LC898217AF_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long LC898217AF_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return LC898217AF_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int LC898217AF_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int LC898217AF_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return LC898217AF_Release_Main(a_pstInode, a_pstFile);
}

extern int LC898217AF_GetFileName_Main(unsigned char *pFileName);
int LC898217AF_GetFileName_Main2(unsigned char *pFileName)
{
	return LC898217AF_GetFileName_Main(pFileName);
}

extern int LC898217AFA_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int LC898217AFA_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return LC898217AFA_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long LC898217AFA_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long LC898217AFA_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return LC898217AFA_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int LC898217AFA_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int LC898217AFA_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return LC898217AFA_Release_Main(a_pstInode, a_pstFile);
}

extern int LC898217AFA_GetFileName_Main(unsigned char *pFileName);
int LC898217AFA_GetFileName_Main2(unsigned char *pFileName)
{
	return LC898217AFA_GetFileName_Main(pFileName);
}

extern int LC898217AFB_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int LC898217AFB_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return LC898217AFB_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long LC898217AFB_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long LC898217AFB_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return LC898217AFB_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int LC898217AFB_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int LC898217AFB_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return LC898217AFB_Release_Main(a_pstInode, a_pstFile);
}

extern int LC898217AFB_GetFileName_Main(unsigned char *pFileName);
int LC898217AFB_GetFileName_Main2(unsigned char *pFileName)
{
	return LC898217AFB_GetFileName_Main(pFileName);
}

extern int LC898217AFC_SetI2Cclient_Main(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int LC898217AFC_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return LC898217AFC_SetI2Cclient_Main(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long LC898217AFC_Ioctl_Main(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long LC898217AFC_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return LC898217AFC_Ioctl_Main(a_pstFile, a_u4Command, a_u4Param);
}

extern int LC898217AFC_Release_Main(struct inode *a_pstInode, struct file *a_pstFile);
int LC898217AFC_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return LC898217AFC_Release_Main(a_pstInode, a_pstFile);
}

extern int LC898217AFC_GetFileName_Main(unsigned char *pFileName);
int LC898217AFC_GetFileName_Main2(unsigned char *pFileName)
{
	return LC898217AFC_GetFileName_Main(pFileName);
}

/* SPDX-License-Identifier: GPL-2.0 */
/* k73: 44 条 lens 槽位名 -> 实际定义符号的真函数转发（不用 asm .set，.set 对未定义符号不产生重定位） */
#include <linux/i2c.h>
#include <linux/fs.h>
#include <linux/spinlock.h>

extern int AK7374AF_SetI2Cclient(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int AK7374AF_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return AK7374AF_SetI2Cclient(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long AK7374AF_Ioctl(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long AK7374AF_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return AK7374AF_Ioctl(a_pstFile, a_u4Command, a_u4Param);
}

extern int AK7374AF_Release(struct inode *a_pstInode, struct file *a_pstFile);
int AK7374AF_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return AK7374AF_Release(a_pstInode, a_pstFile);
}

extern int AK7374AF_GetFileName(unsigned char *pFileName);
int AK7374AF_GetFileName_Main2(unsigned char *pFileName)
{
	return AK7374AF_GetFileName(pFileName);
}

extern int GT9772AF_SetI2Cclient(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int GT9772AF_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return GT9772AF_SetI2Cclient(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long GT9772AF_Ioctl(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long GT9772AF_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return GT9772AF_Ioctl(a_pstFile, a_u4Command, a_u4Param);
}

extern int GT9772AF_Release(struct inode *a_pstInode, struct file *a_pstFile);
int GT9772AF_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return GT9772AF_Release(a_pstInode, a_pstFile);
}

extern int GT9772AF_GetFileName(unsigned char *pFileName);
int GT9772AF_GetFileName_Main2(unsigned char *pFileName)
{
	return GT9772AF_GetFileName(pFileName);
}

extern int LC898212XDAF_F_SetI2Cclient(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int LC898212XDAF_F_SetI2Cclient_Main2(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return LC898212XDAF_F_SetI2Cclient(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long LC898212XDAF_F_Ioctl(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long LC898212XDAF_F_Ioctl_Main2(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return LC898212XDAF_F_Ioctl(a_pstFile, a_u4Command, a_u4Param);
}

extern int LC898212XDAF_F_Release(struct inode *a_pstInode, struct file *a_pstFile);
int LC898212XDAF_F_Release_Main2(struct inode *a_pstInode, struct file *a_pstFile)
{
	return LC898212XDAF_F_Release(a_pstInode, a_pstFile);
}

extern int LC898212XDAF_F_GetFileName(unsigned char *pFileName);
int LC898212XDAF_F_GetFileName_Main2(unsigned char *pFileName)
{
	return LC898212XDAF_F_GetFileName(pFileName);
}
